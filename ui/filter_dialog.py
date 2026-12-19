# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Dialog with the filters of a collection, built from its queryables."""

from typing import Any

from qgis.PyQt.QtCore import QEvent, QRect, QSize, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor, QPalette
from qgis.PyQt.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QStyle,
    QStyledItemDelegate,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from emi_stac.core.queryables import BOOLEAN, INTEGER, NUMBER, Queryable
from emi_stac.models.search_params import Condition
from emi_stac.ui.recipe_delegate import ACTION_SIZE, ICON_SIZE, PADDING, ROW_HEIGHT
from emi_stac.ui.recipe_settings import HEADER_COLOR
from emi_stac.ui.result_delegate import tinted
from emi_stac.utils.i18n import TranslatableMixin
from emi_stac.utils.icons import plugin_icon, vendor_icon

# Shown instead of the CQL2 operators.
OPERATOR_LABELS = {"=": "=", "<>": "≠", "<": "<", "<=": "≤", ">": ">", ">=": "≥"}
CONDITION_ROLE = Qt.ItemDataRole.UserRole
VISIBLE_ROWS = 4
EDIT = "edit"
REMOVE = "remove"
ACTIONS = (EDIT, REMOVE)
NUMBER_LIMIT = 1e12
INTEGER_LIMIT = 2**31 - 1
DECIMALS = 2


def _field(label: str, widget: QWidget, parent: QWidget) -> QVBoxLayout:
    """Label above its field, as in the settings forms."""
    layout = QVBoxLayout()
    layout.setSpacing(2)
    layout.addWidget(QLabel(label, parent))
    layout.addWidget(widget)
    return layout


def describe(condition: Condition, queryables: list[Queryable]) -> str:
    """E.g. "Orbit State = descending", for tooltips."""
    title = next(
        (q.title for q in queryables if q.name == condition.name), condition.name
    )
    value = condition.value
    if isinstance(value, float):
        value = f"{value:g}"
    return f"{title} {OPERATOR_LABELS.get(condition.op, condition.op)} {value}"


class FilterForm(TranslatableMixin, QWidget):
    """Field, operator and value of one condition, labels above."""

    def __init__(self, queryables: list[Queryable], parent=None) -> None:
        super().__init__(parent)
        self.queryables = queryables
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.field_combo = QComboBox(self)
        for queryable in queryables:
            self.field_combo.addItem(queryable.title, queryable.name)
            index = self.field_combo.count() - 1
            self.field_combo.setItemData(
                index, queryable.name, Qt.ItemDataRole.ToolTipRole
            )
        self.op_combo = QComboBox(self)
        self.value_widget: QWidget = QLineEdit(self)
        self.value_layout = _field(self.tr("Value"), self.value_widget, self)
        layout.addLayout(_field(self.tr("Field"), self.field_combo, self), 2)
        layout.addLayout(_field(self.tr("Operator"), self.op_combo, self))
        layout.addLayout(self.value_layout, 2)
        self.field_combo.currentIndexChanged.connect(self._on_field_changed)
        self._on_field_changed()

    @property
    def queryable(self) -> Queryable:
        return self.queryables[max(self.field_combo.currentIndex(), 0)]

    def _on_field_changed(self) -> None:
        queryable = self.queryable
        self.op_combo.clear()
        for op in queryable.operators:
            self.op_combo.addItem(OPERATOR_LABELS[op], op)
        widget = self._value_widget(queryable)
        self.value_layout.replaceWidget(self.value_widget, widget)
        # Hidden at once: deleteLater waits for the event loop.
        self.value_widget.hide()
        self.value_widget.deleteLater()
        self.value_widget = widget

    def _value_widget(self, queryable: Queryable) -> QWidget:
        if queryable.choices:
            combo = QComboBox(self)
            for choice in queryable.choices:
                text = str(choice).lower() if queryable.kind == BOOLEAN else str(choice)
                combo.addItem(text, choice)
            return combo
        low, high = queryable.minimum, queryable.maximum
        if queryable.kind == INTEGER:
            spin = QSpinBox(self)
            spin.setRange(
                int(low if low is not None else -INTEGER_LIMIT),
                int(high if high is not None else INTEGER_LIMIT),
            )
            return spin
        if queryable.kind == NUMBER:
            spin = QDoubleSpinBox(self)
            spin.setDecimals(DECIMALS)
            spin.setRange(
                float(low if low is not None else -NUMBER_LIMIT),
                float(high if high is not None else NUMBER_LIMIT),
            )
            return spin
        edit = QLineEdit(self)
        edit.setPlaceholderText(self.tr("e.g. 23MKS"))
        return edit

    def reset_value(self) -> None:
        widget = self.value_widget
        if isinstance(widget, QComboBox):
            widget.setCurrentIndex(0)
        elif isinstance(widget, QLineEdit):
            widget.clear()
        else:
            widget.setValue(max(widget.minimum(), min(0, widget.maximum())))
        self.op_combo.setCurrentIndex(0)

    def value(self) -> Any:
        widget = self.value_widget
        if isinstance(widget, QComboBox):
            return widget.currentData()
        if isinstance(widget, QSpinBox):
            return widget.value()
        if isinstance(widget, QDoubleSpinBox):
            return widget.value()
        return widget.text().strip()

    def condition(self) -> Condition | None:
        value = self.value()
        if value == "":
            return None
        return Condition(self.queryable.name, self.op_combo.currentData(), value)

    def set_condition(self, condition: Condition) -> bool:
        index = self.field_combo.findData(condition.name)
        if index < 0:
            return False
        self.field_combo.setCurrentIndex(index)
        op_index = self.op_combo.findData(condition.op)
        if op_index < 0:
            return False
        self.op_combo.setCurrentIndex(op_index)
        widget = self.value_widget
        try:
            if isinstance(widget, QComboBox):
                found = widget.findData(condition.value)
                if found < 0:
                    return False
                widget.setCurrentIndex(found)
            elif isinstance(widget, QSpinBox):
                widget.setValue(int(condition.value))
            elif isinstance(widget, QDoubleSpinBox):
                widget.setValue(float(condition.value))
            else:
                widget.setText(str(condition.value))
        except (TypeError, ValueError):
            return False
        return True


class FilterDelegate(TranslatableMixin, QStyledItemDelegate):
    """Condition text, then edit and remove icons, as in the settings lists."""

    actionTriggered = pyqtSignal(int, str)

    def __init__(self, queryables: list[Queryable], parent=None) -> None:
        super().__init__(parent)
        self.queryables = queryables
        self.icons = {EDIT: vendor_icon("edit"), REMOVE: vendor_icon("trash")}
        self.hover: tuple[int, str] | None = None

    def sizeHint(self, option, index) -> QSize:  # noqa: ARG002
        return QSize(200, ROW_HEIGHT)

    @staticmethod
    def action_rects(rect: QRect) -> dict[str, QRect]:
        top = rect.top() + (rect.height() - ACTION_SIZE) // 2
        right = rect.right() - PADDING
        return {
            name: QRect(
                right - (i + 1) * ACTION_SIZE + 1, top, ACTION_SIZE, ACTION_SIZE
            )
            for i, name in enumerate(reversed(ACTIONS))
        }

    def action_at(self, rect: QRect, pos) -> str:
        return next(
            (n for n, area in self.action_rects(rect).items() if area.contains(pos)),
            "",
        )

    def paint(self, painter, option, index) -> None:
        condition = index.data(CONDITION_ROLE)
        if condition is None:
            super().paint(painter, option, index)
            return
        painter.save()
        style = option.widget.style() if option.widget else QApplication.style()
        style.drawPrimitive(
            QStyle.PrimitiveElement.PE_PanelItemViewItem, option, painter, option.widget
        )
        line = QColor(option.palette.color(QPalette.ColorRole.Mid))
        line.setAlpha(90)
        painter.setPen(line)
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        role = (
            QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        )
        color = option.palette.color(role)
        rects = self.action_rects(option.rect)
        text_rect = QRect(
            option.rect.left() + PADDING,
            option.rect.top(),
            rects[EDIT].left() - option.rect.left() - 2 * PADDING,
            option.rect.height(),
        )
        painter.setPen(color)
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            option.fontMetrics.elidedText(
                describe(condition, self.queryables),
                Qt.TextElideMode.ElideRight,
                text_rect.width(),
            ),
        )
        offset = (ACTION_SIZE - ICON_SIZE) // 2
        for action, area in rects.items():
            if self.hover == (index.row(), action):
                hover = QColor(option.palette.color(QPalette.ColorRole.Highlight))
                hover.setAlpha(40)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(hover)
                painter.drawRoundedRect(area, 4, 4)
            target = area.adjusted(offset, offset, -offset, -offset)
            if selected:
                painter.drawPixmap(target, tinted(self.icons[action], ICON_SIZE, color))
            else:
                self.icons[action].paint(painter, target)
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
        ):
            action = self.action_at(option.rect, event.pos())
            if action:
                self.actionTriggered.emit(index.row(), action)
                return True
        return super().editorEvent(event, model, option, index)

    def helpEvent(self, event, view, option, index) -> bool:
        action = self.action_at(option.rect, event.pos())
        if action and event.type() == QEvent.Type.ToolTip:
            text = self.tr("Edit") if action == EDIT else self.tr("Remove")
            QToolTip.showText(event.globalPos(), text, view)
            return True
        return super().helpEvent(event, view, option, index)


class FilterDialog(TranslatableMixin, QDialog):
    """Form to add or edit a condition over the list of conditions.

    Same layout as the composition and index lists of the settings.
    """

    def __init__(
        self, queryables: list[Queryable], collection: str = "", parent=None
    ) -> None:
        super().__init__(parent)
        title = self.tr("Filters")
        self.setWindowTitle(f"{title}: {collection}" if collection else title)
        self.setWindowIcon(plugin_icon())
        self.setMinimumWidth(560)
        self.queryables = queryables
        self.editing_row = -1
        layout = QVBoxLayout(self)
        self.form = FilterForm(queryables, self)
        layout.addWidget(self.form)

        self.message = QLabel(self)
        self.message.setWordWrap(True)
        self.cancel_button = QPushButton(self.tr("Cancel"), self)
        self.cancel_button.clicked.connect(self.clear_form)
        self.submit_button = QPushButton(self.tr("Add"), self)
        self.submit_button.clicked.connect(self.submit)
        buttons = QHBoxLayout()
        buttons.addWidget(self.message, 1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.submit_button)
        layout.addLayout(buttons)

        self.header = QLabel(self)
        self.header.setMargin(8)
        self.header.setAutoFillBackground(True)
        self.header.setBackgroundRole(QPalette.ColorRole.Button)
        self.list = QListWidget(self)
        self.list.setMouseTracking(True)
        self.list.setUniformItemSizes(True)
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.delegate = FilterDelegate(queryables, self.list)
        self.list.setItemDelegate(self.delegate)
        self.delegate.actionTriggered.connect(self.trigger)
        self.list.itemDoubleClicked.connect(
            lambda item: self.trigger(self.list.row(item), EDIT)
        )
        frame = QFrame(self)
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        frame_layout.setSpacing(0)
        frame_layout.addWidget(self.header)
        frame_layout.addWidget(self.list)
        # Four rows in view; the rest scrolls.
        self.list.setFixedHeight(VISIBLE_ROWS * ROW_HEIGHT + 2 * self.list.frameWidth())
        layout.addWidget(frame)
        layout.addStretch(1)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Reset,
            self,
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.reset_button.setToolTip(self.tr("Remove all the filters"))
        self.reset_button.clicked.connect(self.clear)
        layout.addWidget(self.buttons)
        self.clear_form()
        self._update_header()

    @property
    def ok_button(self) -> QPushButton:
        return self.buttons.button(QDialogButtonBox.StandardButton.Ok)

    @property
    def reset_button(self) -> QPushButton:
        return self.buttons.button(QDialogButtonBox.StandardButton.Reset)

    # form

    def clear_form(self) -> None:
        self.editing_row = -1
        self.form.field_combo.setCurrentIndex(0)
        self.form.reset_value()
        self.submit_button.setText(self.tr("Add"))
        self.cancel_button.setVisible(False)
        self.message.clear()

    def submit(self) -> bool:
        condition = self.form.condition()
        if condition is None:
            self.message.setText(self.tr("Enter the value."))
            return False
        if 0 <= self.editing_row < self.list.count():
            self.list.item(self.editing_row).setData(CONDITION_ROLE, condition)
            row = self.editing_row
        else:
            self._append(condition)
            row = self.list.count() - 1
        self.list.setCurrentRow(row)
        self.clear_form()
        return True

    # list

    def _append(self, condition: Condition) -> None:
        item = QListWidgetItem()
        item.setData(CONDITION_ROLE, condition)
        self.list.addItem(item)
        self._update_header()

    def _update_header(self) -> None:
        self.header.setText(
            f'<b style="color:{HEADER_COLOR}">{self.tr("Filters")} '
            f"({self.list.count()})</b>"
        )

    def set_conditions(self, conditions: list[Condition]) -> None:
        names = {q.name for q in self.queryables}
        for condition in conditions:
            if condition.name in names:
                self._append(condition)

    def conditions(self) -> list[Condition]:
        return [
            self.list.item(row).data(CONDITION_ROLE) for row in range(self.list.count())
        ]

    def trigger(self, row: int, action: str) -> None:
        if not 0 <= row < self.list.count():
            return
        condition = self.list.item(row).data(CONDITION_ROLE)
        self.list.setCurrentRow(row)
        if action == EDIT:
            if self.form.set_condition(condition):
                self.editing_row = row
                self.submit_button.setText(self.tr("Update"))
                self.cancel_button.setVisible(True)
                self.message.clear()
        elif action == REMOVE:
            if row == self.editing_row:
                self.clear_form()
            elif row < self.editing_row:
                self.editing_row -= 1
            self.list.takeItem(row)
            self._update_header()

    def clear(self) -> None:
        self.clear_form()
        self.list.clear()
        self._update_header()
