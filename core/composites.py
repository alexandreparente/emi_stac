# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Band compositions and indices of a STAC item, built as VRTs."""

import re
from functools import cache
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from osgeo import gdal
from qgis.analysis import QgsRasterCalculator, QgsRasterCalculatorEntry
from qgis.core import QgsCoordinateTransformContext, QgsRasterLayer
from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.core import recipes
from emi_stac.core.access import open_dataset
from emi_stac.core.formula import muparser_expression, qgis_expression
from emi_stac.core.recipes import Recipe, formula_bands
from emi_stac.core.rgb_composer import (
    find_by_common_name,
    find_by_rules,
    find_visual,
    load_rules,
    select_rgb,
    single_image,
)
from emi_stac.models.asset import Asset, LayerKind
from emi_stac.models.item import Item

# Older catalogs use swir1/swir2 or the band name only.
ALIASES = {
    "swir16": ("swir16", "swir1"),
    "swir22": ("swir22", "swir2"),
    "nir": ("nir", "nir08", "nir narrow"),
}
NORMALIZED_DIFFERENCE = re.compile(
    r"^\(\s*(\w+)\s*-\s*(\w+)\s*\)\s*/\s*\(\s*\1\s*\+\s*\2\s*\)$"
)


def canonical_band(name: str) -> str:
    name = name.lower()
    for canonical, names in ALIASES.items():
        if name in names:
            return canonical
    return name


def _resolution(asset: Asset) -> float:
    return asset.gsd if asset.gsd is not None else float("inf")


def band_assets(item: Item) -> dict[str, Asset]:
    """Single-band rasters by common name, keeping the finest resolution."""
    found: dict[str, Asset] = {}
    for asset in item.assets.values():
        if asset.layer_kind != LayerKind.RASTER or len(asset.bands) != 1:
            continue
        name = canonical_band(asset.bands[0].common_name)
        if not name:
            continue
        current = found.get(name)
        if current is None or _resolution(asset) < _resolution(current):
            found[name] = asset
    if not all(c in found for c in ("red", "green", "blue")):
        rgb = find_by_rules(item, load_rules())
        found.update(zip(("red", "green", "blue"), rgb, strict=False))
    return found


def _find_band(item: Item, bands: dict[str, Asset], name: str) -> Asset | None:
    """By common name (or an alias), else by asset key."""
    found = bands.get(canonical_band(name))
    if found is not None:
        return found
    return next(
        (
            a
            for key, a in item.assets.items()
            if key.lower() == name.lower() and a.layer_kind == LayerKind.RASTER
        ),
        None,
    )


def product_assets(item: Item, recipe: Recipe) -> list[Asset]:
    """Asset of each band of the recipe; empty when one is missing."""
    bands = band_assets(item)
    found = [_find_band(item, bands, name) for name in recipe.band_names]
    if not found or None in found:
        return []
    return found


def natural_color(item: Item) -> tuple[Asset | None, list[Asset], str]:
    """What the card eye opens, in this order:

    1. a ready image: the visual (or TCI) asset;
    2. the red, green and blue bands: the user's Natural color recipe, then
       eo:common_name, then the collection rules (rgb_rules.json);
    3. one band: the only raster, or the first data raster;
    4. nothing: the reason is set and the eye is grey.
    """
    visual = find_visual(item)
    if visual is not None:
        return visual, [], ""
    natural = recipes.current(recipes.RGB, "natural_color")
    bands = (
        (product_assets(item, natural) if natural is not None else [])
        or find_by_common_name(item)
        or find_by_rules(item, load_rules())
    )
    if bands:
        return None, bands, ""
    image = single_image(item)
    return image, [], "" if image is not None else select_rgb(item).reason


def can_view(item: Item) -> bool:
    image, bands, _reason = natural_color(item)
    return image is not None or bool(bands)


def available_products(item: Item) -> tuple[list[Recipe], list[Recipe]]:
    """Visible compositions and indices that the item has the bands for."""
    return (
        [r for r in recipes.visible(recipes.RGB) if product_assets(item, r)],
        [r for r in recipes.visible(recipes.INDEX) if product_assets(item, r)],
    )


def _overview_factors(dataset) -> list[int]:
    band = dataset.GetRasterBand(1)
    factors = []
    for i in range(band.GetOverviewCount()):
        width = band.GetOverview(i).XSize
        if width:
            factors.append(round(dataset.RasterXSize / width))
    return sorted(f for f in set(factors) if f > 1)


def _source_xml(path: str, dataset, grid, scale_offset) -> str:
    """ComplexSource placed on the grid of the finest band.

    Without a DstRect GDAL maps source pixels 1:1, so a 20 m band would cover
    only a quarter of a 10 m grid.
    """
    gt, ref = dataset.GetGeoTransform(), grid.GetGeoTransform()
    x_off = (gt[0] - ref[0]) / ref[1]
    y_off = (gt[3] - ref[3]) / ref[5]
    x_size = dataset.RasterXSize * gt[1] / ref[1]
    y_size = dataset.RasterYSize * gt[5] / ref[5]
    scale, offset = scale_offset
    scaling = ""
    if scale is not None or offset is not None:
        scaling = (
            f"<ScaleOffset>{offset or 0.0!r}</ScaleOffset>"
            f"<ScaleRatio>{1.0 if scale is None else scale!r}</ScaleRatio>"
        )
    nodata = dataset.GetRasterBand(1).GetNoDataValue()
    nodata_xml = f"<NODATA>{nodata!r}</NODATA>" if nodata is not None else ""
    return (
        f"<ComplexSource><SourceFilename>{escape(path)}</SourceFilename>"
        "<SourceBand>1</SourceBand>"
        f'<SrcRect xOff="0" yOff="0" xSize="{dataset.RasterXSize}" '
        f'ySize="{dataset.RasterYSize}"/>'
        f'<DstRect xOff="{x_off!r}" yOff="{y_off!r}" xSize="{x_size!r}" '
        f'ySize="{y_size!r}"/>'
        f"{scaling}{nodata_xml}</ComplexSource>"
    )


def _write(output: str, xml: str) -> str:
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    Path(output).write_text(xml, encoding="utf-8")
    return output


def _dataset_xml(grid, bands: str) -> str:
    transform = ",".join(repr(v) for v in grid.GetGeoTransform())
    # Virtual overviews read the COG overviews, so the map does not fetch the
    # full resolution bands at small scales.
    factors = _overview_factors(grid)
    overviews = (
        f"<OverviewList>{' '.join(str(f) for f in factors)}</OverviewList>"
        if factors
        else ""
    )
    return (
        f'<VRTDataset rasterXSize="{grid.RasterXSize}" '
        f'rasterYSize="{grid.RasterYSize}">'
        f"<SRS>{escape(grid.GetProjection())}</SRS>"
        f"<GeoTransform>{transform}</GeoTransform>"
        f"{bands}{overviews}</VRTDataset>"
    )


def _derived_band(function: str, sources: list[str], arguments: str = "") -> str:
    return (
        '<VRTRasterBand dataType="Float32" band="1" '
        'subClass="VRTDerivedRasterBand">'
        "<NoDataValue>nan</NoDataValue>"
        f"<PixelFunctionType>{function}</PixelFunctionType>{arguments}"
        "<SourceTransferType>Float32</SourceTransferType>"
        f"{''.join(sources)}</VRTRasterBand>"
    )


def _named(source: str, name: str) -> str:
    return source.replace("<ComplexSource>", f'<ComplexSource name="{name}">', 1)


@cache
def supports_expression() -> bool:
    """GDAL 3.11+ built with muparser evaluates formulas inside a VRT."""
    probe = "/vsimem/emistac_expression_probe.tif"
    dataset = gdal.GetDriverByName("GTiff").Create(probe, 1, 1, 1, gdal.GDT_Byte)
    dataset.GetRasterBand(1).Fill(2)
    dataset = None
    xml = (
        '<VRTDataset rasterXSize="1" rasterYSize="1">'
        '<VRTRasterBand dataType="Float32" band="1" '
        'subClass="VRTDerivedRasterBand">'
        "<PixelFunctionType>expression</PixelFunctionType>"
        '<PixelFunctionArguments expression="a * 2" dialect="muparser"/>'
        f'<SimpleSource name="a"><SourceFilename>{probe}</SourceFilename>'
        "<SourceBand>1</SourceBand></SimpleSource></VRTRasterBand></VRTDataset>"
    )
    try:
        opened = gdal.Open(xml)
        return opened is not None and opened.ReadAsArray()[0][0] == 4  # noqa: PLR2004
    except RuntimeError:
        return False
    finally:
        gdal.Unlink(probe)


def _calculate(
    grid, sources: list[str], names: list[str], formula: str, output: str, feedback
) -> str:
    """Old GDAL: the QGIS raster calculator writes the index to a GeoTIFF.

    It reads the whole scene, so it is slower than a VRT computed on display.
    """
    bands = "".join(
        f'<VRTRasterBand dataType="Float32" band="{i}">{source}</VRTRasterBand>'
        for i, source in enumerate(sources, 1)
    )
    stack_path = _write(
        str(Path(output).with_suffix(".bands.vrt")), _dataset_xml(grid, bands)
    )
    stack = QgsRasterLayer(stack_path, "bands", "gdal")
    entries = []
    for i, name in enumerate(names, 1):
        entry = QgsRasterCalculatorEntry()
        entry.ref = f"{name}@1"
        entry.raster = stack
        entry.bandNumber = i
        entries.append(entry)
    target = str(Path(output).with_suffix(".tif"))
    calculator = QgsRasterCalculator(
        qgis_expression(formula),
        target,
        "GTiff",
        stack.extent(),
        stack.crs(),
        stack.width(),
        stack.height(),
        entries,
        QgsCoordinateTransformContext(),
    )
    if calculator.processCalculation(feedback) != QgsRasterCalculator.Result.Success:
        raise RuntimeError(
            calculator.lastError()
            or QCoreApplication.translate("EmiSTAC", "Could not compute the index.")
        )
    return target


def build_index_vrt(
    paths: list[str],
    output: str,
    scale_offsets: list[tuple[float | None, float | None]] | None = None,
    formula: str = "",
    names: list[str] | None = None,
    *,
    feedback=None,
    expression: bool | None = None,
) -> str:
    """Index of the bands named in the formula; returns the file to open.

    Bands are put on the grid of the finest one and converted to reflectance
    with their STAC scale and offset, which do not cancel in the ratio.
    Normalized differences use the norm_diff pixel function of every GDAL;
    other formulas the expression function of GDAL 3.11+, or the QGIS raster
    calculator. `expression` forces that choice, for tests.
    """
    datasets = [open_dataset(path) for path in paths]
    grid = min(datasets, key=lambda d: abs(d.GetGeoTransform()[1]))
    scale_offsets = scale_offsets or [(None, None)] * len(paths)
    sources = [
        _source_xml(path, dataset, grid, so)
        for path, dataset, so in zip(paths, datasets, scale_offsets, strict=True)
    ]
    names = names or list(formula_bands(formula))
    if not formula or NORMALIZED_DIFFERENCE.match(formula.strip()):
        band = _derived_band("norm_diff", sources)
    elif supports_expression() if expression is None else expression:
        arguments = (
            "<PixelFunctionArguments expression="
            f'{quoteattr(muparser_expression(formula))} dialect="muparser"/>'
        )
        named = [_named(s, n) for s, n in zip(sources, names, strict=True)]
        band = _derived_band("expression", named, arguments)
    else:
        return _calculate(grid, sources, names, formula, output, feedback)
    _write(output, _dataset_xml(grid, band))
    if gdal.Open(output) is None:
        raise RuntimeError(
            QCoreApplication.translate(
                "EmiSTAC", "This GDAL version cannot compute the index."
            )
        )
    return output
