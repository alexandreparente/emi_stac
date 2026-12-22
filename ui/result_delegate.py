# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Result card: thumbnail, item id, date and sensor, with a column of icons."""

from qgis.PyQt.QtCore import QLocale, QPoint, QRect, QSize, Qt
from qgis.PyQt.QtGui import QColor, QFont, QIcon, QPalette
from qgis.PyQt.QtWidgets import QStyle, QStyledItemDelegate

from emi_stac.core.asset_service import download_first
from emi_stac.core.composites import eye_assets
from emi_stac.models.item import Item
from emi_stac.ui.results_model import ITEM_ROLE, STATE_NONE, THUMBNAIL_STATE_ROLE
from emi_stac.ui.widgets.action_list import (
    paint_hover,
    paint_icon,
    paint_item_background,
)
from emi_stac.utils.icons import icon

THUMB_SIZE = 120
MARGIN = 6
SPACING = 10
ROW_HEIGHT = THUMB_SIZE + 2 * MARGIN
ACTION_SIZE = 24
ICON_SIZE = 20
ICON_GAP = 12
CLOUD_GAP = 4
ACTION_VIEW = "view"
ACTION_DOWNLOAD = "download"
ACTIONS = (ACTION_VIEW, ACTION_DOWNLOAD)
# What the eye can do for an item.
VIEW_READY = "ready"
VIEW_NOTHING = "nothing"
VIEW_DOWNLOAD_FIRST = "download_first"


def date_text(item: Item) -> str:
    acquired = item.acquired
    if acquired is None:
        return "—"
    return QLocale().toString(acquired.date(), QLocale.FormatType.ShortFormat)


def platform_label(platform: str) -> str:
    """'sentinel-2b' -> 'Sentinel-2B'; mixed-case names are kept."""
    if not platform or platform != platform.lower():
        return platform
    head, _, tail = platform.partition("-")
    return f"{head.capitalize()}-{tail.upper()}" if tail else head.capitalize()


def sensor_text(item: Item) -> str:
    parts = [platform_label(item.platform)]
    if item.gsd:
        parts.append(f"{item.gsd:g} m")
    return " · ".join(p for p in parts if p)


def cloud_text(item: Item) -> str:
    cloud = item.cloud_cover
    return f"{cloud:.0f}%" if cloud is not None else "—"


class ResultDelegate(QStyledItemDelegate):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.icons = {
            ACTION_VIEW: icon("eye"),
            ACTION_DOWNLOAD: icon("download"),
        }
        self.cloud_icon = icon("cloud")
        self.hover: tuple[int, str] | None = None
        self._view_states: dict[str, str] = {}

    def enabled(self, item: Item, action: str) -> bool:
        return action != ACTION_VIEW or self.view_state(item) == VIEW_READY

    def view_state(self, item: Item) -> str:
        """The eye is grey unless this is VIEW_READY."""
        if item.uid not in self._view_states:
            assets = eye_assets(item)
            if not assets:
                state = VIEW_NOTHING
            elif download_first(item, assets):
                state = VIEW_DOWNLOAD_FIRST
            else:
                state = VIEW_READY
            self._view_states[item.uid] = state
        return self._view_states[item.uid]

    def reset_view_states(self) -> None:
        """To call when the settings or the files on disk change."""
        self._view_states.clear()

    def sizeHint(self, option, index) -> QSize:  # noqa: ARG002
        return QSize(option.rect.width(), ROW_HEIGHT)

    @staticmethod
    def icon_rects(rect: QRect) -> list[QRect]:
        """Cloud, view and download: one column, same size, centered."""
        count = 1 + len(ACTIONS)
        height = count * ACTION_SIZE + (count - 1) * ICON_GAP
        left = rect.right() - MARGIN - ACTION_SIZE
        top = rect.top() + (ROW_HEIGHT - height) // 2
        return [
            QRect(left, top + i * (ACTION_SIZE + ICON_GAP), ACTION_SIZE, ACTION_SIZE)
            for i in range(count)
        ]

    @classmethod
    def action_rects(cls, rect: QRect) -> dict[str, QRect]:
        return dict(zip(ACTIONS, cls.icon_rects(rect)[1:], strict=True))

    def action_at(self, rect: QRect, pos: QPoint) -> str | None:
        for name, area in self.action_rects(rect).items():
            if area.adjusted(-4, -4, 4, 4).contains(pos):
                return name
        return None

    def paint(self, painter, option, index) -> None:
        item = index.data(ITEM_ROLE)
        if item is None:
            super().paint(painter, option, index)
            return
        painter.save()
        paint_item_background(painter, option, separator=False)
        rect = option.rect
        self._paint_thumbnail(painter, index, rect)

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        text_role = (
            QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        )
        text_color = option.palette.color(text_role)
        muted = QColor(text_color)
        muted.setAlpha(170)

        metrics = option.fontMetrics
        cloud_area, *_ = self.icon_rects(rect)
        actions = self.action_rects(rect)
        clouds = cloud_text(item)
        cloud_width = metrics.horizontalAdvance(clouds)
        text_left = rect.left() + MARGIN + THUMB_SIZE + SPACING
        text_right = cloud_area.left() - CLOUD_GAP - cloud_width - SPACING
        width = max(10, text_right - text_left)
        line = metrics.height() + 4
        top = rect.top() + (ROW_HEIGHT - 3 * line) // 2

        bold = QFont(option.font)
        bold.setBold(True)
        bold.setPointSizeF(option.font.pointSizeF() * 1.15)
        lines = (
            (bold, text_color, item.id),
            (option.font, muted, date_text(item)),
            (option.font, muted, sensor_text(item)),
        )
        for i, (font, color, text) in enumerate(lines):
            painter.setFont(font)
            painter.setPen(color)
            elided = painter.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideRight, width
            )
            painter.drawText(
                QRect(text_left, top + i * line, width, line),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                elided,
            )

        # cloud cover to the left of its icon, as large as the action icons
        painter.setFont(option.font)
        painter.setPen(muted)
        painter.drawText(
            QRect(
                cloud_area.left() - CLOUD_GAP - cloud_width,
                cloud_area.top(),
                cloud_width,
                cloud_area.height(),
            ),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            clouds,
        )
        offset = (ACTION_SIZE - ICON_SIZE) // 2
        self._paint_icon(
            painter,
            self.cloud_icon,
            cloud_area.adjusted(offset, offset, -offset, -offset),
            text_color if selected else None,
        )
        for name, area in actions.items():
            enabled = self.enabled(item, name)
            if enabled and self.hover == (index.row(), name):
                paint_hover(painter, option, area.adjusted(-3, -3, 3, 3))
            self._paint_icon(
                painter,
                self.icons[name],
                area.adjusted(offset, offset, -offset, -offset),
                text_color if selected else None,
                enabled=enabled,
            )
        painter.restore()

    @staticmethod
    def _paint_icon(
        painter, source: QIcon, area: QRect, color, *, enabled: bool = True
    ) -> None:
        if enabled:
            paint_icon(painter, source, area, color)
        else:
            source.paint(painter, area, mode=QIcon.Mode.Disabled)

    def _paint_thumbnail(self, painter, index, rect: QRect) -> None:
        area = QRect(rect.left() + MARGIN, rect.top() + MARGIN, THUMB_SIZE, THUMB_SIZE)
        image = index.data(Qt.ItemDataRole.DecorationRole)
        if image is not None and not image.isNull():
            scaled = image.scaled(
                area.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawImage(
                area.left() + (THUMB_SIZE - scaled.width()) // 2,
                area.top() + (THUMB_SIZE - scaled.height()) // 2,
                scaled,
            )
            return
        background = QColor(128, 128, 128, 40)
        painter.fillRect(area, background)
        mode = (
            QIcon.Mode.Disabled
            if index.data(THUMBNAIL_STATE_ROLE) == STATE_NONE
            else QIcon.Mode.Normal
        )
        size = 32
        self.cloud_icon.paint(
            painter,
            QRect(
                area.center().x() - size // 2, area.center().y() - size // 2, size, size
            ),
            Qt.AlignmentFlag.AlignCenter,
            mode,
        )
