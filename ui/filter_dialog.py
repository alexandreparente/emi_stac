# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Dialog with the filters of a collection, built from its queryables."""

from typing import Any

from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from emi_stac.core.queryables import BOOLEAN, INTEGER, NUMBER, Queryable
from emi_stac.models.search_params import Condition
from emi_stac.utils.i18n import TranslatableMixin
from emi_stac.utils.icons import plugin_icon, vendor_icon

# Shown instead of the CQL2 operators.
OPERATOR_LABELS = {"=": "=", "<>": "≠", "<": "<", "<=": "≤", ">": ">", ">=": "≥"}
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


class FilterRow(TranslatableMixin, QWidget):
    """Field, operator and value of one condition."""

    removed = pyqtSignal(object)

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
        self.remove_button = QToolButton(self)
        self.remove_button.setIcon(vendor_icon("trash"))
        self.remove_button.setAutoRaise(True)
        layout.addWidget(self.field_combo, 2)
        layout.addWidget(self.op_combo)
        layout.addWidget(self.value_widget, 2)
        layout.addWidget(self.remove_button)
        self.field_combo.currentIndexChanged.connect(self._on_field_changed)
        self.remove_button.clicked.connect(lambda: self.removed.emit(self))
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
        self.layout().replaceWidget(self.value_widget, widget)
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
        edit.setPlaceholderText(self.tr("Value"))
        return edit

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


class FilterDialog(TranslatableMixin, QDialog):
    """Rows of conditions; OK applies them, Reset removes them all."""

    def __init__(
        self, queryables: list[Queryable], collection: str = "", parent=None
    ) -> None:
        super().__init__(parent)
        title = self.tr("Filters")
        self.setWindowTitle(f"{title}: {collection}" if collection else title)
        self.setWindowIcon(plugin_icon())
        self.setMinimumWidth(560)
        self.queryables = queryables
        self.rows: list[FilterRow] = []
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(self.tr("Filter the images by:"), self))
        self.rows_layout = QVBoxLayout()
        layout.addLayout(self.rows_layout)
        self.empty_label = QLabel(self.tr("No filter. Use + to add one."), self)
        self.empty_label.setEnabled(False)
        layout.addWidget(self.empty_label)
        self.add_button = QPushButton(self.tr("+ Add filter"), self)
        row = QHBoxLayout()
        row.addWidget(self.add_button)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addStretch(1)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Reset,
            self,
        )
        layout.addWidget(self.buttons)
        self.add_button.clicked.connect(lambda: self.add_row())
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.reset_button.clicked.connect(self.clear)
        self._update_empty()

    @property
    def ok_button(self) -> QPushButton:
        return self.buttons.button(QDialogButtonBox.StandardButton.Ok)

    @property
    def reset_button(self) -> QPushButton:
        return self.buttons.button(QDialogButtonBox.StandardButton.Reset)

    def add_row(self, condition: Condition | None = None) -> FilterRow | None:
        row = FilterRow(self.queryables, self)
        if condition is not None and not row.set_condition(condition):
            row.deleteLater()
            return None
        row.removed.connect(self._remove_row)
        self.rows.append(row)
        self.rows_layout.addWidget(row)
        self._update_empty()
        return row

    def set_conditions(self, conditions: list[Condition]) -> None:
        for condition in conditions:
            self.add_row(condition)

    def conditions(self) -> list[Condition]:
        return [c for c in (row.condition() for row in self.rows) if c is not None]

    def _remove_row(self, row: FilterRow) -> None:
        if row in self.rows:
            self.rows.remove(row)
            self.rows_layout.removeWidget(row)
            row.hide()
            row.deleteLater()
        self._update_empty()

    def _update_empty(self) -> None:
        self.empty_label.setVisible(not self.rows)

    def clear(self) -> None:
        for row in list(self.rows):
            self._remove_row(row)
