# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from dataclasses import dataclass, field

from emi_stac.models.link import Link, find_link, parse_links


@dataclass
class Collection:
    id: str
    title: str = ""
    description: str = ""
    license: str = ""
    keywords: list[str] = field(default_factory=list)
    bbox: list[float] | None = None
    interval: list[str | None] = field(default_factory=list)
    item_assets: dict = field(default_factory=dict)
    summaries: dict = field(default_factory=dict)
    stac_extensions: list[str] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    url: str = ""

    @classmethod
    def from_dict(cls, data: dict, base_url: str = "") -> "Collection":
        extent = data.get("extent") or {}
        links = parse_links(data.get("links"), base_url)
        self_link = find_link(links, "self")
        bboxes = (extent.get("spatial") or {}).get("bbox") or []
        intervals = (extent.get("temporal") or {}).get("interval") or []
        return cls(
            id=str(data.get("id") or ""),
            title=str(data.get("title") or ""),
            description=str(data.get("description") or ""),
            license=str(data.get("license") or ""),
            keywords=list(data.get("keywords") or []),
            bbox=bboxes[0] if bboxes and isinstance(bboxes[0], list) else None,
            interval=intervals[0]
            if intervals and isinstance(intervals[0], list)
            else [],
            item_assets=data.get("item_assets") or {},
            summaries=data.get("summaries") or {},
            stac_extensions=list(data.get("stac_extensions") or []),
            links=links,
            url=self_link.href if self_link else base_url,
        )

    @property
    def display_name(self) -> str:
        return self.title or self.id

    @property
    def has_eo(self) -> bool | None:
        """Whether cloud cover is expected; None when the collection is silent."""
        if "eo:cloud_cover" in self.summaries:
            return True
        if any("/eo/" in ext for ext in self.stac_extensions):
            return True
        # Some catalogs (e.g. Planetary Computer) omit the eo extension but
        # still describe eo fields in summaries or item_assets.
        if any(key.startswith("eo:") for key in self.summaries):
            return True
        if any(
            isinstance(asset, dict) and any(k.startswith("eo:") for k in asset)
            for asset in self.item_assets.values()
        ):
            return True
        if not self.stac_extensions and not self.summaries:
            return None
        return False
