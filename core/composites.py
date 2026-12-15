# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-2.0-or-later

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


def build_index_vrt(paths: list[str], output: str) -> str:
    """(a - b) / (a + b) through the GDAL norm_diff pixel function."""
    first = gdal.Open(paths[0])
    if first is None:
        raise RuntimeError(
            QCoreApplication.translate("emiSTAC", "Could not open {path}").format(
                path=paths[0]
            )
        )
    finest = first
    for path in paths[1:]:
        dataset = gdal.Open(path)
        if dataset is None:
            raise RuntimeError(
                QCoreApplication.translate("emiSTAC", "Could not open {path}").format(
                    path=path
                )
            )
        if abs(dataset.GetGeoTransform()[1]) < abs(finest.GetGeoTransform()[1]):
            finest = dataset
    transform = ",".join(repr(v) for v in finest.GetGeoTransform())
    sources = "".join(
        "<ComplexSource><SourceFilename>"
        f"{escape(path)}</SourceFilename><SourceBand>1</SourceBand>"
        "<UseMaskBand>true</UseMaskBand></ComplexSource>"
        for path in paths
    )
    xml = (
        f'<VRTDataset rasterXSize="{finest.RasterXSize}" '
        f'rasterYSize="{finest.RasterYSize}">'
        f"<SRS>{escape(finest.GetProjection())}</SRS>"
        f"<GeoTransform>{transform}</GeoTransform>"
        '<VRTRasterBand dataType="Float32" band="1" '
        'subClass="VRTDerivedRasterBand">'
        "<NoDataValue>nan</NoDataValue>"
        "<PixelFunctionType>norm_diff</PixelFunctionType>"
        f"{sources}</VRTRasterBand></VRTDataset>"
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
