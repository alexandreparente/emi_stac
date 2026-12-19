# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from dataclasses import dataclass, field
from enum import Enum

from emi_stac.models.item import Item
from emi_stac.models.link import Link


class CloudFilterMode(Enum):
    NONE = "none"
    CQL2_TEXT = "cql2-text"
    CQL2_JSON = "cql2-json"
    QUERY = "query"
    CLIENT = "client"


@dataclass
class Capabilities:
    root_url: str
    title: str = ""
    is_api: bool = False
    search_url: str = ""
    search_get: bool = False
    search_post: bool = False
    collections_url: str = ""
    filter_cql2_text: bool = False
    filter_cql2_json: bool = False
    query: bool = False
    sort: bool = False
    conformance: list[str] = field(default_factory=list)

    @property
    def can_search(self) -> bool:
        return bool(self.search_url) and (self.search_get or self.search_post)

    @property
    def id_like(self) -> bool:
        """Search by part of the id: CQL2 like, or locally in static catalogs."""
        return not self.can_search or self.cloud_filter_mode() in (
            CloudFilterMode.CQL2_TEXT,
            CloudFilterMode.CQL2_JSON,
        )

    def cloud_filter_mode(self) -> CloudFilterMode:
        if self.filter_cql2_text and self.search_get:
            return CloudFilterMode.CQL2_TEXT
        if self.filter_cql2_json and self.search_post:
            return CloudFilterMode.CQL2_JSON
        if self.query and self.search_post:
            return CloudFilterMode.QUERY
        return CloudFilterMode.CLIENT


@dataclass
class ItemPage:
    items: list[Item] = field(default_factory=list)
    number_matched: int | None = None
    number_returned: int | None = None
    next_link: Link | None = None
    client_filtered: int = 0
