# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from dataclasses import dataclass, field
from datetime import datetime, timezone

MAX_CLOUD = 100


def to_rfc3339(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class SearchParams:
    collections: list[str] = field(default_factory=list)
    bbox: list[float] | None = None
    intersects: dict | None = None
    start: datetime | None = None
    end: datetime | None = None
    max_cloud: int | None = None
    limit: int = 50

    def datetime_range(self) -> str | None:
        """RFC 3339 instant or interval, open ends as '..'."""
        if self.start is None and self.end is None:
            return None
        if self.start is not None and self.end is not None and self.start == self.end:
            return to_rfc3339(self.start)
        start = to_rfc3339(self.start) if self.start else ".."
        end = to_rfc3339(self.end) if self.end else ".."
        return f"{start}/{end}"

    @property
    def has_cloud_filter(self) -> bool:
        return self.max_cloud is not None and self.max_cloud < MAX_CLOUD
