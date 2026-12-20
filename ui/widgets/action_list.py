# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""List rows with action icons, and the titled lists of the settings forms."""

from qgis.PyQt.QtCore import QEvent, QRect, QSize, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from qgis.PyQt.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from emi_stac.utils.i18n import TranslatableMixin

ROW_HEIGHT = 34
ICON_SIZE = 16
ACTION_SIZE = 26
PADDING = 10
DISABLED_OPACITY = 0.3
HOVER_ALPHA = 40
HEADER_COLOR = "#000000"  # same black as the plugin icons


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


def paint_item_background(painter, option, *, separator: bool = True) -> None:
    style = option.widget.style() if option.widget else QApplication.style()
    style.drawPrimitive(
        QStyle.PrimitiveElement.PE_PanelItemViewItem, option, painter, option.widget
    )
    if separator:
        line = QColor(option.palette.color(QPalette.ColorRole.Mid))
        line.setAlpha(90)
        painter.setPen(line)
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())


def paint_hover(painter, option, area: QRect) -> None:
    hover = QColor(option.palette.color(QPalette.ColorRole.Highlight))
    hover.setAlpha(HOVER_ALPHA)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(hover)
    painter.drawRoundedRect(area, 4, 4)


def paint_icon(painter, source: QIcon, area: QRect, color: QColor | None) -> None:
    """On a selected row the icon takes the highlighted text color."""
    if color is None:
        source.paint(painter, area)
    else:
        painter.drawPixmap(area, tinted(source, area.width(), color))


def text_color(option) -> QColor:
    selected = bool(option.state & QStyle.StateFlag.State_Selected)
    group = (
        QPalette.ColorGroup.Active
        if option.state & QStyle.StateFlag.State_Active
        else QPalette.ColorGroup.Inactive
    )
    role = QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
    return option.palette.color(group, role)


class ActionRowDelegate(QStyledItemDelegate):
    """Text on the left, a row of action icons on the right.

    Subclasses set ACTIONS and give the icon, tooltip and state of each one.
    """

    ACTIONS: tuple[str, ...] = ()
    actionTriggered = pyqtSignal(int, str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.hover: tuple[int, str] | None = None

    def sizeHint(self, option, index) -> QSize:  # noqa: ARG002
        return QSize(200, ROW_HEIGHT)

    @classmethod
    def action_rects(cls, rect: QRect) -> dict[str, QRect]:
        top = rect.top() + (rect.height() - ACTION_SIZE) // 2
        right = rect.right() - PADDING
        return {
            name: QRect(
                right - (i + 1) * ACTION_SIZE + 1, top, ACTION_SIZE, ACTION_SIZE
            )
            for i, name in enumerate(reversed(cls.ACTIONS))
        }

    def action_at(self, rect: QRect, pos) -> str:
        return next(
            (n for n, area in self.action_rects(rect).items() if area.contains(pos)),
            "",
        )

    def has_row(self, index) -> bool:  # noqa: ARG002
        return True

    def action_icon(self, index, action: str) -> QIcon:
        raise NotImplementedError

    def action_enabled(self, index, action: str) -> bool:  # noqa: ARG002
        return True

    def action_opacity(self, index, action: str, *, enabled: bool) -> float:  # noqa: ARG002
        return 1.0 if enabled else DISABLED_OPACITY

    def action_tooltip(self, index, action: str) -> str:  # noqa: ARG002
        return ""

    def row_tooltip(self, index) -> str:  # noqa: ARG002
        return ""

    def paint_text(self, painter, option, index, rect: QRect, color: QColor) -> None:
        raise NotImplementedError

    def paint(self, painter, option, index) -> None:
        if not self.has_row(index):
            super().paint(painter, option, index)
            return
        painter.save()
        paint_item_background(painter, option)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        color = text_color(option)
        rects = self.action_rects(option.rect)
        first = rects[self.ACTIONS[0]]
        text_rect = QRect(
            option.rect.left() + PADDING,
            option.rect.top(),
            first.left() - option.rect.left() - 2 * PADDING,
            option.rect.height(),
        )
        self.paint_text(painter, option, index, text_rect, color)
        offset = (ACTION_SIZE - ICON_SIZE) // 2
        for action, area in rects.items():
            enabled = self.action_enabled(index, action)
            if enabled and self.hover == (index.row(), action):
                paint_hover(painter, option, area)
            painter.setOpacity(self.action_opacity(index, action, enabled=enabled))
            target = area.adjusted(offset, offset, -offset, -offset)
            source = self.action_icon(index, action)
            paint_icon(painter, source, target, color if selected else None)
            painter.setOpacity(1.0)
        painter.restore()

    def editorEvent(self, event, model, option, index) -> bool:
        kind = event.type()
        if kind == QEvent.Type.MouseMove:
            hover = (index.row(), self.action_at(option.rect, event.pos()))
            if hover != self.hover:
                self.hover = hover
                if option.widget is not None:
                    option.widget.viewport().update()
            return False
        if (
            kind == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
            and self.has_row(index)
        ):
            action = self.action_at(option.rect, event.pos())
            if action:
                if self.action_enabled(index, action):
                    self.actionTriggered.emit(index.row(), action)
                return True
        return super().editorEvent(event, model, option, index)

    def helpEvent(self, event, view, option, index) -> bool:
        if event.type() == QEvent.Type.ToolTip and self.has_row(index):
            action = self.action_at(option.rect, event.pos())
            text = (
                self.action_tooltip(index, action)
                if action
                else self.row_tooltip(index)
            )
            if text:
                QToolTip.showText(event.globalPos(), text, view)
                return True
        return super().helpEvent(event, view, option, index)


def field(label: str, widget: QWidget, parent: QWidget) -> QVBoxLayout:
    """Label above its field."""
    layout = QVBoxLayout()
    layout.setSpacing(2)
    layout.addWidget(QLabel(label, parent))
    layout.addWidget(widget)
    return layout


class TitledList(QFrame):
    """List under a header with its title and row count."""

    def __init__(self, title: str, visible_rows: int, parent=None) -> None:
        super().__init__(parent)
        self.title = title
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.header = QLabel(self)
        self.header.setMargin(8)
        self.header.setAutoFillBackground(True)
        self.header.setBackgroundRole(QPalette.ColorRole.Button)
        self.list = QListWidget(self)
        self.list.setMouseTracking(True)
        self.list.setUniformItemSizes(True)
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        # The rest scrolls.
        self.list.setFixedHeight(visible_rows * ROW_HEIGHT + 2 * self.list.frameWidth())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.header)
        layout.addWidget(self.list)
        self.list.model().rowsInserted.connect(self.update_header)
        self.list.model().rowsRemoved.connect(self.update_header)
        self.list.model().modelReset.connect(self.update_header)
        self.update_header()

    def update_header(self, *_args) -> None:
        self.header.setText(
            f'<b style="color:{HEADER_COLOR}">{self.title} ({self.list.count()})</b>'
        )


class FormButtons(TranslatableMixin, QWidget):
    """Message, Cancel and Add or Update under a form that edits a list row."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.message = QLabel(self)
        self.message.setWordWrap(True)
        self.cancel_button = QPushButton(self.tr("Cancel"), self)
        self.submit_button = QPushButton(self.tr("Add"), self)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.message, 1)
        layout.addWidget(self.cancel_button)
        layout.addWidget(self.submit_button)
        self.set_editing(editing=False)

    def set_editing(self, *, editing: bool) -> None:
        self.submit_button.setText(self.tr("Update") if editing else self.tr("Add"))
        self.cancel_button.setVisible(editing)
        self.message.clear()
