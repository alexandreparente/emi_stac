# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-2.0-or-later

"""Plugin preferences. Credentials are never stored here."""

from typing import Any

from qgis.core import QgsSettings

PREFIX = "emiSTAC/"

DEFAULT_LIMIT = 50
DEFAULT_MAX_CLOUD = 100


def value(key: str, default: Any = None, value_type: type | None = None) -> Any:
    settings = QgsSettings()
    if value_type is None:
        return settings.value(PREFIX + key, default)
    return settings.value(PREFIX + key, default, type=value_type)


def set_value(key: str, data: Any) -> None:
    QgsSettings().setValue(PREFIX + key, data)


def download_dir() -> str:
    return value("download/directory", "", str)


def set_download_dir(path: str) -> None:
    set_value("download/directory", path)


def max_concurrent_downloads() -> int:
    return value("download/maxConcurrent", 2, int)


def inactivity_timeout_s() -> int:
    return value("download/inactivityTimeout", 60, int)


def last_search() -> dict:
    return {
        "collections": value("search/collections", [], list) or [],
        "limit": value("search/limit", DEFAULT_LIMIT, int),
        "max_cloud": value("search/maxCloud", DEFAULT_MAX_CLOUD, int),
        "aoi_mode": value("search/aoiMode", "canvas", str),
    }


def save_last_search(
    collections: list[str], limit: int, max_cloud: int, aoi_mode: str
) -> None:
    set_value("search/collections", collections)
    set_value("search/limit", limit)
    set_value("search/maxCloud", max_cloud)
    set_value("search/aoiMode", aoi_mode)
