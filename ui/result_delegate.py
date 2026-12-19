# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Result card: thumbnail, scene, date and sensor, with a column of icons."""

from qgis.PyQt.QtCore import QLocale, QPoint, QRect, QSize, Qt
from qgis.PyQt.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPixmap
from qgis.PyQt.QtWidgets import QApplication, QStyle, QStyledItemDelegate

from emi_stac.core.composites import can_view
from emi_stac.models.item import Item
from emi_stac.ui.results_model import ITEM_ROLE, STATE_NONE, THUMBNAIL_STATE_ROLE
from emi_stac.utils.icons import icon, vendor_icon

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


def tinted(source: QIcon, size: int, color: QColor) -> QPixmap:
    """The icon shape filled with one color, keeping its transparency."""
    pixmap = source.pixmap(size, size)
    result = QPixmap(pixmap.size())
    result.setDevicePixelRatio(pixmap.devicePixelRatio())
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.drawPixmap(0, 0, pixmap)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(result.rect(), color)
    painter.end()
    return result


def cloud_text(item: Item) -> str:
    cloud = item.cloud_cover
    return f"{cloud:.0f}%" if cloud is not None else "—"


class ResultDelegate(QStyledItemDelegate):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.icons = {
            ACTION_VIEW: vendor_icon("eye"),
            ACTION_DOWNLOAD: icon("download"),
        }
        self.cloud_icon = icon("cloud")
        self.placeholder = icon("cloud")
        self.hover: tuple[int, str] | None = None
        self._viewable: dict[str, bool] = {}

    def enabled(self, item: Item, action: str) -> bool:
        """The eye is grey when the item has no image or RGB bands to open."""
        if action != ACTION_VIEW:
            return True
        if item.uid not in self._viewable:
            self._viewable[item.uid] = can_view(item)
        return self._viewable[item.uid]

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
                hover = QColor(option.palette.color(QPalette.ColorRole.Highlight))
                hover.setAlpha(40)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(hover)
                painter.drawRoundedRect(area.adjusted(-3, -3, 3, 3), 4, 4)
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
        # on a selected card the icons take the highlighted text color
        if not enabled:
            source.paint(painter, area, mode=QIcon.Mode.Disabled)
        elif color is None:
            source.paint(painter, area)
        else:
            painter.drawPixmap(area, tinted(source, area.width(), color))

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
