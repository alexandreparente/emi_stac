# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from pathlib import Path

from qgis.PyQt.QtGui import QIcon

ICONS_DIR = Path(__file__).resolve().parent.parent / "icons"
# Font Awesome Free icons, with their licence next to them.
VENDOR_ICONS_DIR = ICONS_DIR.parent / "vendor" / "font"


def icon(name: str) -> QIcon:
    return QIcon(str(ICONS_DIR / f"{name}.svg"))


def vendor_icon(name: str) -> QIcon:
    return QIcon(str(VENDOR_ICONS_DIR / f"{name}.svg"))


def plugin_icon() -> QIcon:
    return QIcon(str(ICONS_DIR.parent / "icon.svg"))
