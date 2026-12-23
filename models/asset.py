# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from dataclasses import dataclass, field
from enum import Enum
from pathlib import PurePosixPath
from urllib.parse import urlsplit


class LayerKind(Enum):
    RASTER = "raster"
    VECTOR = "vector"
    POINT_CLOUD = "pointcloud"


RASTER_TYPES = ("image/tiff", "image/vnd.stac.geotiff", "image/jp2", "image/x-geotiff")
VECTOR_TYPES = (
    "application/geo+json",
    "application/vnd.flatgeobuf",
    "application/vnd.apache.parquet",
    "application/x-parquet",
    "application/geopackage+sqlite3",
)
POINT_CLOUD_TYPES = ("application/vnd.laszip+copc", "application/vnd.laszip")
IMAGE_TYPES = ("image/png", "image/jpeg", "image/jpg", "image/webp", "image/gif")

RASTER_EXT = (".tif", ".tiff", ".jp2", ".vrt")
VECTOR_EXT = (".geojson", ".fgb", ".parquet", ".geoparquet", ".gpkg")
POINT_CLOUD_EXT = (".laz", ".las")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif")
# Largest raster preview (pixels per side, or bytes) fetched as a thumbnail.
SMALL_RASTER_PIXELS = 1024
SMALL_RASTER_BYTES = 2_000_000
# For addresses without a file name, such as the OData ".../$value".
MIME_EXTENSIONS = {
    "application/geo+json": ".geojson",
    "application/geopackage+sqlite3": ".gpkg",
    "application/json": ".json",
    "application/vnd.apache.parquet": ".parquet",
    "application/vnd.flatgeobuf": ".fgb",
    "application/vnd.laszip+copc": ".copc.laz",
    "application/x-hdf": ".h5",
    "application/x-netcdf": ".nc",
    "application/xml": ".xml",
    "application/zip": ".zip",
    "image/jp2": ".jp2",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/tiff": ".tif",
    "image/vnd.stac.geotiff": ".tif",
    "text/xml": ".xml",
}
# Multi-file stores that cannot be fetched as a single file.
NOT_DOWNLOADABLE = ("zarr", "tiledb")


def _first_number(*values) -> float | None:
    for val in values:
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
    return None


@dataclass
class Band:
    name: str = ""
    common_name: str = ""
    description: str = ""
    center_wavelength: float | None = None
    gsd: float | None = None
    data_type: str = ""
    nodata: float | None = None
    scale: float | None = None
    offset: float | None = None

    @classmethod
    def from_dict(cls, data: dict) -> "Band":
        return cls(
            name=str(data.get("name") or ""),
            common_name=str(
                data.get("eo:common_name") or data.get("common_name") or ""
            ),
            description=str(data.get("description") or ""),
            center_wavelength=_first_number(
                data.get("eo:center_wavelength"), data.get("center_wavelength")
            ),
            gsd=_first_number(
                data.get("gsd"),
                data.get("raster:spatial_resolution"),
                data.get("spatial_resolution"),
            ),
            data_type=str(data.get("data_type") or data.get("raster:data_type") or ""),
            nodata=_first_number(data.get("nodata"), data.get("raster:nodata")),
            scale=_first_number(data.get("scale"), data.get("raster:scale")),
            offset=_first_number(data.get("offset"), data.get("raster:offset")),
        )


def _merge_bands(*band_lists: list) -> list[Band]:
    """Merge eo:bands, raster:bands and bands (STAC 1.1) by position."""
    merged: list[dict] = []
    for bands in band_lists:
        if not isinstance(bands, list):
            continue
        for index, band in enumerate(bands):
            if not isinstance(band, dict):
                continue
            if index >= len(merged):
                merged.append({})
            merged[index].update({k: v for k, v in band.items() if v is not None})
    return [Band.from_dict(b) for b in merged]


@dataclass
class Asset:
    key: str
    href: str
    title: str = ""
    description: str = ""
    media_type: str = ""
    roles: list[str] = field(default_factory=list)
    size: int | None = None
    checksum: str = ""
    gsd: float | None = None
    bands: list[Band] = field(default_factory=list)
    alternate: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, key: str, data: dict, defaults: dict | None = None) -> "Asset":
        """Build from an item asset, using collection item_assets as defaults."""
        merged = dict(defaults or {})
        merged.update(data or {})
        size = merged.get("file:size")
        bands = _merge_bands(
            merged.get("eo:bands"), merged.get("raster:bands"), merged.get("bands")
        )
        gsd = _first_number(merged.get("gsd"))
        if gsd is None:
            gsd = next((b.gsd for b in bands if b.gsd), None)
        roles = merged.get("roles") or []
        return cls(
            key=key,
            href=str(merged.get("href") or ""),
            title=str(merged.get("title") or ""),
            description=str(merged.get("description") or ""),
            media_type=str(merged.get("type") or ""),
            roles=[str(r) for r in roles] if isinstance(roles, list) else [],
            size=int(size) if isinstance(size, (int, float)) else None,
            checksum=str(merged.get("file:checksum") or ""),
            gsd=gsd,
            bands=bands,
            alternate=merged.get("alternate") or {},
            raw=merged,
        )

    @property
    def display_name(self) -> str:
        return self.title or self.key

    @property
    def extension(self) -> str:
        path = urlsplit(self.href).path.lower().rstrip("/")
        if path.endswith(".copc.laz"):
            return ".copc.laz"
        return PurePosixPath(path).suffix

    @property
    def file_name(self) -> str:
        name = PurePosixPath(urlsplit(self.href).path).name
        if name and not name.startswith("$"):
            return name
        local = PurePosixPath(str(self.raw.get("file:local_path") or "")).name
        if local:
            return local
        extension = MIME_EXTENSIONS.get(self.mime, "")
        if self.key.lower().endswith(extension):
            return self.key
        return self.key + extension

    @property
    def mime(self) -> str:
        return self.media_type.split(";")[0].strip().lower()

    def has_role(self, *roles: str) -> bool:
        return any(r in self.roles for r in roles)

    @property
    def is_downloadable(self) -> bool:
        """Same rule as QgsStacAsset.isDownloadable() (QGIS >= 4.0)."""
        # TODO: use QgsStacAsset.isDownloadable() once QGIS 3.44 is dropped.
        if not self.href:
            return False
        text = f"{self.media_type} {self.href}".lower()
        return not any(token in text for token in NOT_DOWNLOADABLE)

    @property
    def is_cloud_optimized(self) -> bool:
        media = self.media_type.lower().replace(" ", "")
        if "cloud-optimized" in media or "cloud_optimized" in media:
            return True
        if self.mime in ("application/vnd.flatgeobuf", "application/vnd.laszip+copc"):
            return True
        if self.mime in ("application/vnd.apache.parquet", "application/x-parquet"):
            return True
        return self.extension in (".fgb", ".copc.laz", ".parquet", ".geoparquet")

    @property
    def is_image(self) -> bool:
        if self.mime in IMAGE_TYPES:
            return True
        if self.mime and self.mime != "application/octet-stream":
            return False
        if self.extension in IMAGE_EXT:
            return True
        # Untyped preview links (e.g. OData "$value" URLs) are still images.
        return self.has_role("thumbnail", "overview") and self.layer_kind is None

    @property
    def is_small_raster(self) -> bool:
        """A raster small enough to decode as an image (e.g. a GeoTIFF preview)."""
        if self.layer_kind is not LayerKind.RASTER:
            return False
        shape = self.raw.get("proj:shape")
        if isinstance(shape, list) and shape:
            return all(isinstance(n, int) and n <= SMALL_RASTER_PIXELS for n in shape)
        return self.size is not None and self.size <= SMALL_RASTER_BYTES

    @property
    def layer_kind(self) -> LayerKind | None:
        mime, ext = self.mime, self.extension
        if mime in POINT_CLOUD_TYPES or ext in (".copc.laz", *POINT_CLOUD_EXT):
            return LayerKind.POINT_CLOUD
        if self.href.endswith("ept.json"):
            return LayerKind.POINT_CLOUD
        if mime in RASTER_TYPES or (not mime and ext in RASTER_EXT):
            return LayerKind.RASTER
        if mime in VECTOR_TYPES or (not mime and ext in VECTOR_EXT):
            return LayerKind.VECTOR
        if mime == "application/json" and ext == ".geojson":
            return LayerKind.VECTOR
        return None

    @property
    def is_raster(self) -> bool:
        return self.layer_kind == LayerKind.RASTER

    def http_href(self) -> str:
        """HTTP(S) location, using alternate assets or the public S3 endpoint."""
        if self.href.startswith(("http://", "https://")):
            return self.href
        for alt in self.alternate.values():
            href = alt.get("href", "") if isinstance(alt, dict) else ""
            if href.startswith(("http://", "https://")):
                return href
        if self.href.startswith("s3://"):
            bucket, _, key = self.href[5:].partition("/")
            return f"https://{bucket}.s3.amazonaws.com/{key}"
        return self.href
