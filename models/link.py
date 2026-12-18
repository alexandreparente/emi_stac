# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from dataclasses import dataclass, field
from urllib.parse import urljoin


@dataclass
class Link:
    href: str
    rel: str = ""
    media_type: str = ""
    title: str = ""
    method: str = "GET"
    body: dict | None = None
    merge: bool = False
    headers: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict, base_url: str = "") -> "Link":
        href = str(data.get("href") or "")
        if base_url:
            href = urljoin(base_url, href)
        body = data.get("body")
        headers = data.get("headers")
        return cls(
            href=href,
            rel=str(data.get("rel") or ""),
            media_type=str(data.get("type") or ""),
            title=str(data.get("title") or ""),
            method=str(data.get("method") or "GET").upper(),
            body=body if isinstance(body, dict) else None,
            merge=bool(data.get("merge", False)),
            headers=headers if isinstance(headers, dict) else {},
        )


def parse_links(data: list | None, base_url: str = "") -> list[Link]:
    if not isinstance(data, list):
        return []
    return [Link.from_dict(d, base_url) for d in data if isinstance(d, dict)]


def find_link(links: list[Link], rel: str, method: str | None = None) -> Link | None:
    for link in links:
        if link.rel == rel and (method is None or link.method == method):
            return link
    return None
