# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from dataclasses import dataclass, field
from datetime import datetime, timezone

from emi_stac.models.asset import Asset
from emi_stac.models.link import Link, find_link, parse_links

# Earth Search and INPE BDC: thumbnail; Planetary Computer: rendered_preview;
# Copernicus Data Space: thumbnail or quicklook.
THUMBNAIL_KEYS = ("thumbnail", "thumb", "quicklook", "ql", "browse", "preview")
MGRS_KEYS = ("mgrs:utm_zone", "mgrs:latitude_band", "mgrs:grid_square")
PREVIEW_KEYS = ("rendered_preview", "preview", "overview", "quicklook", "browse")


def parse_datetime(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    text = value.strip().replace("Z", "+00:00").replace("z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = datetime.fromisoformat(text[:19])
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


@dataclass
class Item:
    id: str
    collection: str = ""
    geometry: dict | None = None
    bbox: list[float] | None = None
    properties: dict = field(default_factory=dict)
    assets: dict[str, Asset] = field(default_factory=dict)
    links: list[Link] = field(default_factory=list)
    stac_version: str = ""
    stac_extensions: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(
        cls, data: dict, item_assets: dict | None = None, base_url: str = ""
    ) -> "Item":
        defaults = item_assets or {}
        assets = {
            key: Asset.from_dict(key, value, defaults.get(key))
            for key, value in (data.get("assets") or {}).items()
            if isinstance(value, dict)
        }
        links = parse_links(data.get("links"), base_url)
        collection = data.get("collection") or ""
        if not collection:
            parent = find_link(links, "collection")
            collection = parent.href.rstrip("/").rsplit("/", 1)[-1] if parent else ""
        return cls(
            id=str(data.get("id") or ""),
            collection=str(collection),
            geometry=data.get("geometry"),
            bbox=data.get("bbox"),
            properties=data.get("properties") or {},
            assets=assets,
            links=links,
            stac_version=str(data.get("stac_version") or ""),
            stac_extensions=list(data.get("stac_extensions") or []),
            raw=data,
        )

    @property
    def uid(self) -> str:
        return f"{self.collection}/{self.id}"

    @property
    def acquired(self) -> datetime | None:
        props = self.properties
        return parse_datetime(props.get("datetime")) or parse_datetime(
            props.get("start_datetime")
        )

    @property
    def cloud_cover(self) -> float | None:
        value = self.properties.get("eo:cloud_cover")
        return float(value) if isinstance(value, (int, float)) else None

    @property
    def platform(self) -> str:
        return str(self.properties.get("platform") or "")

    @property
    def instruments(self) -> list[str]:
        value = self.properties.get("instruments") or []
        return [str(v) for v in value] if isinstance(value, list) else [str(value)]

    @property
    def gsd(self) -> float | None:
        value = self.properties.get("gsd")
        return float(value) if isinstance(value, (int, float)) else None

    @property
    def tile(self) -> str:
        """Grid cell (MGRS tile, WRS path/row, BDC tile) when the item has one."""
        props = self.properties
        for key in ("s2:mgrs_tile", "mgrs:tile", "tile_id", "bdc:tile"):
            if props.get(key):
                return str(props[key]).removeprefix("MGRS-")
        if all(props.get(k) is not None for k in MGRS_KEYS):
            return "".join(str(props[k]) for k in MGRS_KEYS)
        grid = str(props.get("grid:code") or "")
        if grid:
            return grid.split("-", 1)[-1]
        path, row = props.get("landsat:wrs_path"), props.get("landsat:wrs_row")
        if path is not None and row is not None:
            return f"{path}/{row}"
        tiles = props.get("bdc:tiles")
        if isinstance(tiles, list) and tiles:
            return str(tiles[0])
        return ""

    @property
    def title(self) -> str:
        return str(self.properties.get("title") or self.id)

    @property
    def self_href(self) -> str:
        link = find_link(self.links, "self")
        return link.href if link else ""

    def _images(self) -> list[Asset]:
        return [a for a in self.assets.values() if a.is_image and a.href]

    def _pick(self, roles: tuple[str, ...], keys: tuple[str, ...]) -> Asset | None:
        images = self._images()
        for role in roles:
            for asset in images:
                if asset.has_role(role):
                    return asset
        lowered = {a.key.lower(): a for a in images}
        for key in keys:
            if key in lowered:
                return lowered[key]
        for key in keys:
            for name, asset in lowered.items():
                if key in name:
                    return asset
        return None

    def _small_raster(self) -> Asset | None:
        """Fallback: a small GeoTIFF preview (e.g. the Sentinel-2 SAFE PVI)."""
        for role in ("thumbnail", "overview"):
            for asset in self.assets.values():
                if asset.href and asset.has_role(role) and asset.is_small_raster:
                    return asset
        return None

    @property
    def thumbnail(self) -> Asset | None:
        """Small image for the result list; catalogs name it differently."""
        return (
            self._pick(("thumbnail",), THUMBNAIL_KEYS)
            or self._pick(("overview", "visual"), PREVIEW_KEYS)
            or self._small_raster()
        )

    @property
    def preview(self) -> Asset | None:
        """Larger image for the details page, falling back to the thumbnail."""
        return self._pick(("overview",), PREVIEW_KEYS) or self.thumbnail
