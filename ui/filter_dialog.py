# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Dialog with the filters of a collection, built from its queryables."""

from typing import Any

from qgis.PyQt.QtCore import QRect, Qt
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLineEdit,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from emi_stac.core.queryables import BOOLEAN, INTEGER, NUMBER, Queryable
from emi_stac.models.search_params import Condition
from emi_stac.ui.widgets.action_list import (
    ActionRowDelegate,
    FormButtons,
    TitledList,
    field,
)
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
        self.value_layout = field(self.tr("Value"), self.value_widget, self)
        layout.addLayout(field(self.tr("Field"), self.field_combo, self), 2)
        layout.addLayout(field(self.tr("Operator"), self.op_combo, self))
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


class FilterDelegate(TranslatableMixin, ActionRowDelegate):
    """Condition text, then edit and remove icons, as in the settings lists."""

    ACTIONS = ACTIONS

    def __init__(self, queryables: list[Queryable], parent=None) -> None:
        super().__init__(parent)
        self.queryables = queryables
        self.icons = {EDIT: vendor_icon("edit"), REMOVE: vendor_icon("trash")}

    def has_row(self, index) -> bool:
        return index.data(CONDITION_ROLE) is not None

    def action_icon(self, index, action: str):  # noqa: ARG002
        return self.icons[action]

    def action_tooltip(self, index, action: str) -> str:  # noqa: ARG002
        return self.tr("Edit") if action == EDIT else self.tr("Remove")

    def paint_text(self, painter, option, index, rect: QRect, color: QColor) -> None:
        painter.setPen(color)
        painter.drawText(
            rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            option.fontMetrics.elidedText(
                describe(index.data(CONDITION_ROLE), self.queryables),
                Qt.TextElideMode.ElideRight,
                rect.width(),
            ),
        )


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

        self.form_buttons = FormButtons(self)
        self.message = self.form_buttons.message
        self.cancel_button = self.form_buttons.cancel_button
        self.cancel_button.clicked.connect(self.clear_form)
        self.submit_button = self.form_buttons.submit_button
        self.submit_button.clicked.connect(self.submit)
        layout.addWidget(self.form_buttons)

        frame = TitledList(self.tr("Filters"), VISIBLE_ROWS, self)
        self.header = frame.header
        self.list = frame.list
        self.delegate = FilterDelegate(queryables, self.list)
        self.list.setItemDelegate(self.delegate)
        self.delegate.actionTriggered.connect(self.trigger)
        self.list.itemDoubleClicked.connect(
            lambda item: self.trigger(self.list.row(item), EDIT)
        )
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
        self.form_buttons.set_editing(editing=False)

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
                self.form_buttons.set_editing(editing=True)
        elif action == REMOVE:
            if row == self.editing_row:
                self.clear_form()
            elif row < self.editing_row:
                self.editing_row -= 1
            self.list.takeItem(row)

    def clear(self) -> None:
        self.clear_form()
        self.list.clear()
