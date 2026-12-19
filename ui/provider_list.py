# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Default STAC connections, each restored on its own."""

from qgis.PyQt.QtCore import QEvent, QRect, QSize, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor, QPalette
from qgis.PyQt.QtWidgets import (
    QApplication,
    QFrame,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from emi_stac.core.default_providers import (
    DEFAULT_PROVIDERS,
    add_provider,
    provider_exists,
)
from emi_stac.ui.recipe_delegate import (
    ACTION_SIZE,
    DISABLED_OPACITY,
    ICON_SIZE,
    PADDING,
    ROW_HEIGHT,
)
from emi_stac.ui.result_delegate import tinted
from emi_stac.utils.i18n import TranslatableMixin
from emi_stac.utils.icons import vendor_icon

PROVIDER_ROLE = Qt.ItemDataRole.UserRole  # (name, url)
EXISTS_ROLE = Qt.ItemDataRole.UserRole + 1
HEADER_COLOR = "#000000"


class ProviderDelegate(TranslatableMixin, QStyledItemDelegate):
    """Connection name and a restore icon, inactive when it exists."""

    restoreRequested = pyqtSignal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.icon = vendor_icon("redo")
        self.hover_row = -1

    def sizeHint(self, option, index) -> QSize:  # noqa: ARG002
        return QSize(200, ROW_HEIGHT)

    @staticmethod
    def icon_rect(rect: QRect) -> QRect:
        top = rect.top() + (rect.height() - ACTION_SIZE) // 2
        return QRect(
            rect.right() - PADDING - ACTION_SIZE + 1, top, ACTION_SIZE, ACTION_SIZE
        )

    def paint(self, painter, option, index) -> None:
        painter.save()
        style = option.widget.style() if option.widget else QApplication.style()
        style.drawPrimitive(
            QStyle.PrimitiveElement.PE_PanelItemViewItem, option, painter, option.widget
        )
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        line = QColor(option.palette.color(QPalette.ColorRole.Mid))
        line.setAlpha(90)
        painter.setPen(line)
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        text_color = option.palette.color(
            QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        )
        area = self.icon_rect(option.rect)
        name, _url = index.data(PROVIDER_ROLE)
        painter.setPen(text_color)
        text_rect = QRect(
            option.rect.left() + PADDING,
            option.rect.top(),
            area.left() - option.rect.left() - 2 * PADDING,
            option.rect.height(),
        )
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            option.fontMetrics.elidedText(
                name, Qt.TextElideMode.ElideRight, text_rect.width()
            ),
        )
        exists = bool(index.data(EXISTS_ROLE))
        if not exists and self.hover_row == index.row():
            hover = QColor(option.palette.color(QPalette.ColorRole.Highlight))
            hover.setAlpha(40)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(hover)
            painter.drawRoundedRect(area, 4, 4)
        offset = (ACTION_SIZE - ICON_SIZE) // 2
        target = area.adjusted(offset, offset, -offset, -offset)
        painter.setOpacity(DISABLED_OPACITY if exists else 1.0)
        if selected:
            painter.drawPixmap(target, tinted(self.icon, ICON_SIZE, text_color))
        else:
            self.icon.paint(painter, target)
        painter.restore()

    def editorEvent(self, event, model, option, index) -> bool:
        kind = event.type()
        if kind not in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease):
            return super().editorEvent(event, model, option, index)
        on_icon = self.icon_rect(option.rect).contains(event.pos())
        if kind == QEvent.Type.MouseMove:
            row = index.row() if on_icon else -1
            if row != self.hover_row:
                self.hover_row = row
                if option.widget is not None:
                    option.widget.viewport().update()
            return False
        if event.button() == Qt.MouseButton.LeftButton and on_icon:
            if not index.data(EXISTS_ROLE):
                self.restoreRequested.emit(index.row())
            return True
        return super().editorEvent(event, model, option, index)

    def helpEvent(self, event, view, option, index) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            name, url = index.data(PROVIDER_ROLE)
            if self.icon_rect(option.rect).contains(event.pos()):
                text = (
                    self.tr("This connection already exists")
                    if index.data(EXISTS_ROLE)
                    else self.tr("Restore this connection")
                )
            else:
                text = f"{name}\n{url}"
            QToolTip.showText(event.globalPos(), text, view)
            return True
        return super().helpEvent(event, view, option, index)


class ProviderList(TranslatableMixin, QWidget):
    """Table of the default connections; restoring adds one at a time."""

    restored = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.header = QLabel(self)
        self.header.setMargin(8)
        self.header.setAutoFillBackground(True)
        self.header.setBackgroundRole(QPalette.ColorRole.Button)
        self.list = QListWidget(self)
        self.list.setMouseTracking(True)
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.delegate = ProviderDelegate(self.list)
        self.list.setItemDelegate(self.delegate)
        self.delegate.restoreRequested.connect(self.restore)
        for provider in DEFAULT_PROVIDERS:
            item = QListWidgetItem()
            item.setData(PROVIDER_ROLE, provider)
            self.list.addItem(item)
        self.list.setFixedHeight(
            len(DEFAULT_PROVIDERS) * ROW_HEIGHT + 2 * self.list.frameWidth()
        )
        frame = QFrame(self)
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        frame_layout.setSpacing(0)
        frame_layout.addWidget(self.header)
        frame_layout.addWidget(self.list)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(frame)
        self.header.setText(
            f'<b style="color:{HEADER_COLOR}">'
            f"{self.tr('Default connections')} ({len(DEFAULT_PROVIDERS)})</b>"
        )
        self.refresh()

    def refresh(self) -> None:
        for row in range(self.list.count()):
            item = self.list.item(row)
            item.setData(EXISTS_ROLE, provider_exists(*item.data(PROVIDER_ROLE)))

    def restore(self, row: int) -> None:
        name, url = self.list.item(row).data(PROVIDER_ROLE)
        if add_provider(name, url):
            self.restored.emit(name)
        self.refresh()
