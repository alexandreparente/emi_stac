# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Plugin preferences. Credentials are never stored here."""

import json
from pathlib import Path
from typing import Any

from qgis.core import QgsApplication, QgsSettings
from qgis.PyQt.QtGui import QColor

from emi_stac.models.search_params import SortOrder

PREFIX = "EmiSTAC/"
OLD_PREFIX = "emiSTAC/"  # before the plugin name was written EmiSTAC

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 500
DEFAULT_MAX_CLOUD = 100
DEFAULT_FOOTPRINT_COLOR = QColor(150, 200, 250)
DEFAULT_SELECTED_COLOR = QColor(255, 0, 0)
DEFAULT_TRANSPARENT_BORDERS = True
DEFAULT_REMOTE_COG_ONLY = True
DEFAULT_CONCURRENT_DOWNLOADS = 2
MAX_CONCURRENT_DOWNLOADS = 8


def migrate_old_prefix() -> None:
    """Copy settings saved under the old prefix, once.

    Windows keys are case-insensitive, so there both prefixes are the same.
    """
    store = QgsSettings()
    if store.value(PREFIX + "migrated", False, bool):
        return
    store.beginGroup(OLD_PREFIX.rstrip("/"))
    old = {key: store.value(key) for key in store.allKeys()}
    store.endGroup()
    for key, data in old.items():
        if not store.contains(PREFIX + key):
            store.setValue(PREFIX + key, data)
    store.setValue(PREFIX + "migrated", True)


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


def default_cache_dir() -> str:
    return str(Path(QgsApplication.qgisSettingsDirPath()) / "emistac" / "cache")


def cache_dir() -> str:
    """Files fetched only to show on the map, and generated VRTs."""
    return value("cache/directory", "", str) or default_cache_dir()


def set_cache_dir(path: str) -> None:
    set_value("cache/directory", "" if path == default_cache_dir() else path)


def _color(key: str, default: QColor) -> QColor:
    color = QColor(value(key, default.name(), str))
    return color if color.isValid() else QColor(default)


def footprint_color() -> QColor:
    return _color("map/footprintColor", DEFAULT_FOOTPRINT_COLOR)


def set_footprint_color(color: QColor) -> None:
    set_value("map/footprintColor", color.name())


def selected_color() -> QColor:
    return _color("map/selectedColor", DEFAULT_SELECTED_COLOR)


def set_selected_color(color: QColor) -> None:
    set_value("map/selectedColor", color.name())


def transparent_borders() -> bool:
    return value("map/transparentBorders", DEFAULT_TRANSPARENT_BORDERS, bool)


def set_transparent_borders(enabled: bool) -> None:  # noqa: FBT001
    set_value("map/transparentBorders", enabled)


def remote_cog_only() -> bool:
    """Rasters not declared as COG are added to the map only from disk."""
    return value("map/remoteCogOnly", DEFAULT_REMOTE_COG_ONLY, bool)


def set_remote_cog_only(enabled: bool) -> None:  # noqa: FBT001
    set_value("map/remoteCogOnly", enabled)


def default_providers_registered() -> bool:
    return value("connections/defaultsRegistered", False, bool)


def set_default_providers_registered() -> None:
    set_value("connections/defaultsRegistered", True)


def max_concurrent_downloads() -> int:
    count = value("download/maxConcurrent", DEFAULT_CONCURRENT_DOWNLOADS, int)
    return min(max(count, 1), MAX_CONCURRENT_DOWNLOADS)


def set_max_concurrent_downloads(count: int) -> None:
    set_value("download/maxConcurrent", count)


def inactivity_timeout_s() -> int:
    return value("download/inactivityTimeout", 60, int)


def page_size() -> int:
    """Images requested per result page."""
    size = value("search/limit", DEFAULT_PAGE_SIZE, int)
    return min(max(size, 1), MAX_PAGE_SIZE)


def set_page_size(size: int) -> None:
    set_value("search/limit", size)


def last_search() -> dict:
    return {
        "collections": value("search/collections", [], list) or [],
        "max_cloud": value("search/maxCloud", DEFAULT_MAX_CLOUD, int),
        "aoi_mode": value("search/aoiMode", "canvas", str),
    }


def sort_order() -> SortOrder:
    try:
        return SortOrder(value("search/sortOrder", SortOrder.NEWEST.value, str))
    except ValueError:
        return SortOrder.NEWEST


def set_sort_order(order: SortOrder) -> None:
    set_value("search/sortOrder", order.value)


def filters(key: str) -> list[dict]:
    """Saved filters of a collection, key "catalog url|collection id"."""
    try:
        data = json.loads(value("search/filters", "{}", str) or "{}")
    except ValueError:
        return []
    found = data.get(key) if isinstance(data, dict) else None
    return found if isinstance(found, list) else []


def set_filters(key: str, conditions: list[dict]) -> None:
    try:
        data = json.loads(value("search/filters", "{}", str) or "{}")
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    if conditions:
        data[key] = conditions
    else:
        data.pop(key, None)
    set_value("search/filters", json.dumps(data))


def save_last_search(collections: list[str], max_cloud: int, aoi_mode: str) -> None:
    set_value("search/collections", collections)
    set_value("search/maxCloud", max_cloud)
    set_value("search/aoiMode", aoi_mode)
