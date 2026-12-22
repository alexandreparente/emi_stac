# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Asset classification, labels and download destinations."""

import re
from pathlib import Path

from emi_stac.models.asset import Asset
from emi_stac.models.item import Item
from emi_stac.utils import settings

_UNSAFE = re.compile(r"[^\w.\-]+")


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


def local_copy(item: Item, asset: Asset) -> Path | None:
    """Downloaded or cached copy of the asset, if there is one."""
    for directory in (settings.cache_dir(), settings.download_dir()):
        path = destination_path(directory, item, asset) if directory else None
        if path is not None and path.is_file() and path.stat().st_size > 0:
            return path
    return None


def download_first(item: Item, assets: list[Asset]) -> list[Asset]:
    """Images the settings do not let open remotely and that are not on disk.

    Told by the metadata alone, so that the buttons cost no request.
    """
    if not settings.remote_cog_only():
        return []
    return [
        a
        for a in assets
        if a.is_raster
        and needs_download_to_load(a)
        and not a.is_small_raster
        and local_copy(item, a) is None
    ]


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
