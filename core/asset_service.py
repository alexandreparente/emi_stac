# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Asset classification, grouping and download destinations."""

import re
from pathlib import Path

from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.models.asset import Asset, AssetGroup, LayerKind
from emi_stac.models.item import Item

GROUP_ORDER = (
    AssetGroup.DATA,
    AssetGroup.VISUAL,
    AssetGroup.METADATA,
    AssetGroup.PREVIEW,
    AssetGroup.AUXILIARY,
)
_UNSAFE = re.compile(r"[^\w.\-]+")
SIZE_STEP = 1024.0


def group_label(group: AssetGroup) -> str:
    return {
        AssetGroup.DATA: QCoreApplication.translate("emiSTAC", "Images / bands"),
        AssetGroup.VISUAL: QCoreApplication.translate("emiSTAC", "Visual"),
        AssetGroup.METADATA: QCoreApplication.translate("emiSTAC", "Metadata"),
        AssetGroup.PREVIEW: QCoreApplication.translate("emiSTAC", "Previews"),
        AssetGroup.AUXILIARY: QCoreApplication.translate("emiSTAC", "Auxiliary"),
    }[group]


def grouped_assets(item: Item) -> list[tuple[AssetGroup, list[Asset]]]:
    groups: dict[AssetGroup, list[Asset]] = {g: [] for g in GROUP_ORDER}
    for asset in item.assets.values():
        groups[asset.group].append(asset)
    return [(g, groups[g]) for g in GROUP_ORDER if groups[g]]


def can_load(asset: Asset) -> bool:
    return asset.layer_kind is not None and bool(asset.href)


def needs_download_to_load(asset: Asset) -> bool:
    """Non cloud-optimized files are too slow to read remotely."""
    if asset.layer_kind is None:
        return False
    if asset.href.startswith(("http://", "https://", "s3://")):
        return not asset.is_cloud_optimized
    return False


def safe_name(text: str) -> str:
    return _UNSAFE.sub("_", text).strip("._") or "item"


def destination_path(base_dir: str, item: Item, asset: Asset) -> Path:
    """<destination>/<collection>/<item>/<file>"""
    return (
        Path(base_dir)
        / safe_name(item.collection or "collection")
        / safe_name(item.id)
        / safe_name(asset.file_name)
    )


FORMAT_LABELS = {
    "image/tiff": "GeoTIFF",
    "image/vnd.stac.geotiff": "GeoTIFF",
    "image/jp2": "JPEG 2000",
    "image/png": "PNG",
    "image/jpeg": "JPEG",
    "image/webp": "WebP",
    "application/json": "JSON",
    "application/geo+json": "GeoJSON",
    "application/xml": "XML",
    "text/xml": "XML",
    "text/html": "HTML",
    "text/plain": "Text",
    "application/x-netcdf": "NetCDF",
    "application/x-hdf": "HDF",
    "application/vnd.flatgeobuf": "FlatGeobuf",
    "application/vnd.apache.parquet": "GeoParquet",
    "application/vnd.laszip+copc": "COPC",
    "application/vnd.laszip": "LAZ",
    "application/geopackage+sqlite3": "GeoPackage",
}


def format_label(asset: Asset) -> str:
    """Short format name for the asset list."""
    if asset.mime in FORMAT_LABELS:
        return FORMAT_LABELS[asset.mime]
    return asset.extension.lstrip(".").upper() or asset.mime


def is_image_asset(asset: Asset) -> bool:
    """Raster layers listed under Images; everything else is a resource."""
    return asset.layer_kind == LayerKind.RASTER


def format_size(size: int | None) -> str:
    if size is None:
        return ""
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < SIZE_STEP:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= SIZE_STEP
    return f"{value:.1f} TB"
