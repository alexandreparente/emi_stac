# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Single place for Qt5/Qt6 and QGIS version differences."""

from qgis.PyQt.QtCore import QPoint

try:
    from qgis.PyQt.QtGui import QAction, QActionGroup
except ImportError:
    from qgis.PyQt.QtWidgets import QAction, QActionGroup

__all__ = [
    "QAction",
    "QActionGroup",
    "event_position",
]


def event_position(event) -> QPoint:
    # Qt6 deprecates pos() in favour of position(), which Qt 5.15 lacks.
    if hasattr(event, "position"):
        return event.position().toPoint()
    return event.pos()
