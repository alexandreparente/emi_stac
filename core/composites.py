# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Band compositions and normalized difference indices built as VRTs."""

from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

from osgeo import gdal
from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.core.rgb_composer import find_by_rules, load_rules
from emi_stac.models.asset import Asset, LayerKind
from emi_stac.models.item import Item


@dataclass(frozen=True)
class Product:
    """A composition (3 bands) or an index (2 bands, normalized difference)."""

    key: str
    bands: tuple[str, ...]

    @property
    def is_index(self) -> bool:
        return len(self.bands) == 2  # noqa: PLR2004

    @property
    def label(self) -> str:
        return product_label(self.key)


COMPOSITIONS = (
    Product("natural_color", ("red", "green", "blue")),
    Product("false_color", ("nir", "red", "green")),
    Product("swir", ("swir22", "nir", "red")),
    Product("agriculture", ("swir16", "nir", "blue")),
)
INDICES = (
    Product("ndvi", ("nir", "red")),
    Product("ndwi", ("green", "nir")),
    Product("ndmi", ("nir", "swir16")),
    Product("nbr", ("nir", "swir22")),
    Product("ndbi", ("swir16", "nir")),
)
# Older catalogs use swir1/swir2 or the band name only.
ALIASES = {
    "swir16": ("swir16", "swir1"),
    "swir22": ("swir22", "swir2"),
    "nir": ("nir", "nir08", "nir narrow"),
}


def product_label(key: str) -> str:
    return {
        "natural_color": QCoreApplication.translate("emiSTAC", "Natural color"),
        "false_color": QCoreApplication.translate("emiSTAC", "False color (infrared)"),
        "swir": QCoreApplication.translate("emiSTAC", "Short-wave infrared"),
        "agriculture": QCoreApplication.translate("emiSTAC", "Agriculture"),
        "ndvi": "NDVI",
        "ndwi": "NDWI",
        "ndmi": "NDMI",
        "nbr": "NBR",
        "ndbi": "NDBI",
    }.get(key, key)


BAND_NAMES = {
    "nir": "NIR",
    "red": "Red",
    "green": "Green",
    "blue": "Blue",
    "swir16": "SWIR1",
    "swir22": "SWIR2",
}


def index_name(key: str) -> str:
    return {
        "ndvi": QCoreApplication.translate(
            "emiSTAC", "Normalized Difference Vegetation Index"
        ),
        "ndwi": QCoreApplication.translate(
            "emiSTAC", "Normalized Difference Water Index"
        ),
        "ndmi": QCoreApplication.translate(
            "emiSTAC", "Normalized Difference Moisture Index"
        ),
        "nbr": QCoreApplication.translate("emiSTAC", "Normalized Burn Ratio"),
        "ndbi": QCoreApplication.translate(
            "emiSTAC", "Normalized Difference Built-up Index"
        ),
    }.get(key, key)


def index_tooltip(product: Product) -> str:
    """Full index name and its normalized difference formula."""
    a, b = (BAND_NAMES.get(band, band) for band in product.bands)
    minus = "\u2212"  # typographic minus sign
    return (
        f"{index_name(product.key)}\n{product.label} = ({a} {minus} {b}) / ({a} + {b})"
    )


def _resolution(asset: Asset) -> float:
    return asset.gsd if asset.gsd is not None else float("inf")


def band_assets(item: Item) -> dict[str, Asset]:
    """Single-band rasters by common name, keeping the finest resolution."""
    found: dict[str, Asset] = {}
    for asset in item.assets.values():
        if asset.layer_kind != LayerKind.RASTER or len(asset.bands) != 1:
            continue
        name = asset.bands[0].common_name.lower()
        for canonical, names in ALIASES.items():
            if name in names:
                name = canonical
        if not name:
            continue
        current = found.get(name)
        if current is None or _resolution(asset) < _resolution(current):
            found[name] = asset
    if not all(c in found for c in ("red", "green", "blue")):
        rgb = find_by_rules(item, load_rules())
        found.update(zip(("red", "green", "blue"), rgb, strict=False))
    return found


def available_products(item: Item) -> tuple[list[Product], list[Product]]:
    bands = band_assets(item)
    usable = [p for p in (*COMPOSITIONS, *INDICES) if all(b in bands for b in p.bands)]
    return (
        [p for p in usable if not p.is_index],
        [p for p in usable if p.is_index],
    )


def product_assets(item: Item, product: Product) -> list[Asset]:
    bands = band_assets(item)
    return [bands[b] for b in product.bands]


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
) -> str:
    """(a - b) / (a + b) through the GDAL norm_diff pixel function.

    Bands are put on the grid of the finest one and converted to reflectance
    with their STAC scale and offset, which do not cancel in the ratio.
    """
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
