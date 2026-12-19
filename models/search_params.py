# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

MAX_CLOUD = 100


class SortOrder(Enum):
    NEWEST = "newest"
    OLDEST = "oldest"
    LEAST_CLOUDY = "least_cloudy"


# STAC sort extension: (field, direction) of each order.
SORT_FIELDS = {
    SortOrder.NEWEST: ("properties.datetime", "desc"),
    SortOrder.OLDEST: ("properties.datetime", "asc"),
    SortOrder.LEAST_CLOUDY: ("properties.eo:cloud_cover", "asc"),
}


def to_rfc3339(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class Condition:
    """One filter on an item property, with a CQL2 operator."""

    name: str
    op: str
    value: Any


@dataclass
class SearchParams:
    collections: list[str] = field(default_factory=list)
    bbox: list[float] | None = None
    intersects: dict | None = None
    start: datetime | None = None
    end: datetime | None = None
    max_cloud: int | None = None
    limit: int = 50
    sort: SortOrder | None = None
    filters: list[Condition] = field(default_factory=list)
    # Item ids: a search by id ignores the area, period and filters.
    ids: list[str] = field(default_factory=list)
    # Part of the id, searched with CQL2 like.
    id_text: str = ""

    def datetime_range(self) -> str | None:
        """RFC 3339 instant or interval, open ends as '..'."""
        if self.start is None and self.end is None:
            return None
        if self.start is not None and self.end is not None and self.start == self.end:
            return to_rfc3339(self.start)
        start = to_rfc3339(self.start) if self.start else ".."
        end = to_rfc3339(self.end) if self.end else ".."
        return f"{start}/{end}"

    def sortby_get(self) -> str | None:
        """GET form, e.g. "-properties.datetime"."""
        if self.sort is None:
            return None
        name, direction = SORT_FIELDS[self.sort]
        return ("-" if direction == "desc" else "+") + name

    def sortby_post(self) -> list[dict] | None:
        if self.sort is None:
            return None
        name, direction = SORT_FIELDS[self.sort]
        return [{"field": name, "direction": direction}]

    @property
    def has_cloud_filter(self) -> bool:
        return self.max_cloud is not None and self.max_cloud < MAX_CLOUD

    def id_pattern(self) -> str:
        """CQL2 like pattern; '_' also matches itself."""
        return f"%{self.id_text.replace('%', '_')}%" if self.id_text else ""

    def conditions(self) -> list[Condition]:
        """Cloud cover limit and the other filters, for the catalog."""
        if self.id_text:
            return [Condition("id", "like", self.id_pattern())]
        cloud = (
            [Condition("eo:cloud_cover", "<=", self.max_cloud)]
            if self.has_cloud_filter
            else []
        )
        return cloud + list(self.filters)


def like_matches(value: str, pattern: str) -> bool:
    """CQL2 like: '%' is any text and '_' any character."""
    regex = "".join(
        ".*" if ch == "%" else "." if ch == "_" else re.escape(ch) for ch in pattern
    )
    return re.fullmatch(regex, value, re.DOTALL) is not None
