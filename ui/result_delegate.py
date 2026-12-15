# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-2.0-or-later

"""Result card: thumbnail, scene, date, sensor, clouds and two icon actions."""

from qgis.PyQt.QtCore import QLocale, QPoint, QRect, QSize, Qt
from qgis.PyQt.QtGui import QColor, QFont, QIcon, QPalette
from qgis.PyQt.QtWidgets import QApplication, QStyle, QStyledItemDelegate

from emi_stac.models.item import Item
from emi_stac.ui.results_model import ITEM_ROLE, STATE_NONE, THUMBNAIL_STATE_ROLE
from emi_stac.utils.icons import icon

THUMB_SIZE = 120
MARGIN = 6
SPACING = 10
ROW_HEIGHT = THUMB_SIZE + 2 * MARGIN
ACTION_SIZE = 24
ICON_SIZE = 20
CLOUD_ICON = 14
ACTION_VIEW = "view"
ACTION_DOWNLOAD = "download"
ACTIONS = (ACTION_VIEW, ACTION_DOWNLOAD)


def scene_title(item: Item) -> str:
    return item.tile or item.id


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
        self.icons = {ACTION_VIEW: icon("view"), ACTION_DOWNLOAD: icon("download")}
        self.cloud_icon = icon("cloud")
        self.placeholder = icon("cloud")
        self.hover: tuple[int, str] | None = None

    def sizeHint(self, option, index) -> QSize:  # noqa: ARG002
        return QSize(option.rect.width(), ROW_HEIGHT)

    @staticmethod
    def action_rects(rect: QRect) -> dict[str, QRect]:
        right = rect.right() - MARGIN - ACTION_SIZE
        top = rect.top() + MARGIN + 28
        return {
            name: QRect(right, top + i * (ACTION_SIZE + 12), ACTION_SIZE, ACTION_SIZE)
            for i, name in enumerate(ACTIONS)
        }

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
        style = option.widget.style() if option.widget else QApplication.style()
        style.drawPrimitive(
            QStyle.PrimitiveElement.PE_PanelItemViewItem, option, painter, option.widget
        )
        rect = option.rect
        self._paint_thumbnail(painter, index, rect)

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        text_role = (
            QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        )
        text_color = option.palette.color(text_role)
        muted = QColor(text_color)
        muted.setAlpha(170)

        actions = self.action_rects(rect)
        text_left = rect.left() + MARGIN + THUMB_SIZE + SPACING
        text_right = min(a.left() for a in actions.values()) - SPACING
        width = max(10, text_right - text_left)
        metrics = option.fontMetrics
        line = metrics.height() + 4
        top = rect.top() + (ROW_HEIGHT - 3 * line) // 2

        bold = QFont(option.font)
        bold.setBold(True)
        bold.setPointSizeF(option.font.pointSizeF() * 1.15)
        lines = (
            (bold, text_color, scene_title(item)),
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

        painter.setFont(option.font)
        painter.setPen(muted)
        clouds = cloud_text(item)
        cloud_width = metrics.horizontalAdvance(clouds)
        cloud_rect = QRect(
            rect.right() - MARGIN - cloud_width, rect.top() + MARGIN, cloud_width, line
        )
        painter.drawText(
            cloud_rect,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            clouds,
        )
        self.cloud_icon.paint(
            painter,
            QRect(
                cloud_rect.left() - CLOUD_ICON - 4,
                cloud_rect.center().y() - CLOUD_ICON // 2,
                CLOUD_ICON,
                CLOUD_ICON,
            ),
        )
        for name, area in actions.items():
            if self.hover == (index.row(), name):
                hover = QColor(option.palette.color(QPalette.ColorRole.Highlight))
                hover.setAlpha(40)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(hover)
                painter.drawRoundedRect(area.adjusted(-3, -3, 3, 3), 4, 4)
            offset = (ACTION_SIZE - ICON_SIZE) // 2
            self.icons[name].paint(
                painter, area.adjusted(offset, offset, -offset, -offset)
            )
        painter.restore()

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
        self.placeholder.paint(
            painter,
            QRect(
                area.center().x() - size // 2, area.center().y() - size // 2, size, size
            ),
            Qt.AlignmentFlag.AlignCenter,
            mode,
        )
