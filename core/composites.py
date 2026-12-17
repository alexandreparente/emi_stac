# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Band compositions and indices of a STAC item, built as VRTs."""

import re
from pathlib import Path
from xml.sax.saxutils import escape

from osgeo import gdal
from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.core import recipes
from emi_stac.core.recipes import Recipe
from emi_stac.core.rgb_composer import find_by_rules, load_rules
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


def available_products(item: Item) -> tuple[list[Recipe], list[Recipe]]:
    """Visible compositions and indices that the item has the bands for."""
    return (
        [r for r in recipes.visible(recipes.RGB) if product_assets(item, r)],
        [r for r in recipes.visible(recipes.INDEX) if product_assets(item, r)],
    )


def _open(path: str):
    dataset = gdal.Open(path)
    if dataset is None:
        raise RuntimeError(
            QCoreApplication.translate("emiSTAC", "Could not open {path}").format(
                path=path
            )
        )
    return dataset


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


def build_index_vrt(
    paths: list[str],
    output: str,
    scale_offsets: list[tuple[float | None, float | None]] | None = None,
    formula: str = "",
) -> str:
    """(a - b) / (a + b) through the GDAL norm_diff pixel function.

    Bands are put on the grid of the finest one and converted to reflectance
    with their STAC scale and offset, which do not cancel in the ratio.
    """
    if formula and not NORMALIZED_DIFFERENCE.match(formula.strip()):
        raise RuntimeError(
            QCoreApplication.translate(
                "emiSTAC", "Only normalized differences can be computed."
            )
        )
    datasets = [_open(path) for path in paths]
    grid = min(datasets, key=lambda d: abs(d.GetGeoTransform()[1]))
    scale_offsets = scale_offsets or [(None, None)] * len(paths)
    transform = ",".join(repr(v) for v in grid.GetGeoTransform())
    sources = "".join(
        _source_xml(path, dataset, grid, so)
        for path, dataset, so in zip(paths, datasets, scale_offsets, strict=True)
    )
    # Virtual overviews read the COG overviews, so the map does not fetch the
    # full resolution bands at small scales.
    factors = _overview_factors(grid)
    overviews = (
        f"<OverviewList>{' '.join(str(f) for f in factors)}</OverviewList>"
        if factors
        else ""
    )
    xml = (
        f'<VRTDataset rasterXSize="{grid.RasterXSize}" '
        f'rasterYSize="{grid.RasterYSize}">'
        f"<SRS>{escape(grid.GetProjection())}</SRS>"
        f"<GeoTransform>{transform}</GeoTransform>"
        '<VRTRasterBand dataType="Float32" band="1" '
        'subClass="VRTDerivedRasterBand">'
        "<NoDataValue>nan</NoDataValue>"
        "<PixelFunctionType>norm_diff</PixelFunctionType>"
        "<SourceTransferType>Float32</SourceTransferType>"
        f"{sources}</VRTRasterBand>{overviews}</VRTDataset>"
    )
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    Path(output).write_text(xml, encoding="utf-8")
    if gdal.Open(output) is None:
        raise RuntimeError(
            QCoreApplication.translate(
                "emiSTAC", "This GDAL version cannot compute the index."
            )
        )
    return output
