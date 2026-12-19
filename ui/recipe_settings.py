# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Settings tabs where the user chooses the compositions and indices."""

from dataclasses import replace

from qgis.core import QgsApplication
from qgis.gui import QgsColorRampButton, QgsDoubleSpinBox
from qgis.PyQt.QtGui import QPalette
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from emi_stac.core import recipes
from emi_stac.core.formula import check_formula
from emi_stac.core.recipes import IDENTIFIER, Recipe, color_ramp, ramp_spec
from emi_stac.ui.recipe_delegate import (
    DOWN,
    EDIT,
    LAST,
    RECIPE_ROLE,
    ROW_HEIGHT,
    UP,
    VISIBLE,
    RecipeDelegate,
)
from emi_stac.utils.i18n import TranslatableMixin

# STAC eo:common_name values offered in the band lists.
COMMON_BANDS = (
    "coastal",
    "blue",
    "green",
    "red",
    "yellow",
    "rededge",
    "nir",
    "nir08",
    "nir09",
    "swir16",
    "swir22",
    "lwir",
    "lwir11",
    "lwir12",
    "pan",
)
# Same buttons, in the same order, as the QGIS raster calculator.
CALCULATOR_BUTTONS = (
    ("+", "*", "(", "min", "IF", "cos", "acos"),
    ("-", "/", ")", "max", "AND", "sin", "asin"),
    ("<", ">", "=", "abs", "OR", "tan", "atan"),
    ("<=", ">=", "!=", "^", "sqrt", "log10", "ln"),
)
CALCULATOR_FUNCTIONS = (
    "min",
    "max",
    "abs",
    "IF",
    "cos",
    "sin",
    "tan",
    "acos",
    "asin",
    "atan",
    "sqrt",
    "log10",
    "ln",
)
RANGE_LIMIT = 1e6
VISIBLE_ROWS = {recipes.RGB: 7, recipes.INDEX: 6}
HEADER_COLOR = "#000000"  # same black as the plugin icons


def _band_combo(parent: QWidget, value: str = "") -> QComboBox:
    combo = QComboBox(parent)
    combo.setEditable(True)
    combo.addItems(COMMON_BANDS)
    combo.setCurrentText(value)
    return combo


def _field(label: str, widget: QWidget, parent: QWidget) -> QVBoxLayout:
    """Label above its field, as in the emilayout forms."""
    layout = QVBoxLayout()
    layout.setSpacing(2)
    layout.addWidget(QLabel(label, parent))
    layout.addWidget(widget)
    return layout


def _insert_text(button_text: str) -> str:
    if button_text in CALCULATOR_FUNCTIONS:
        return f"{button_text.lower()}("
    if button_text in "()":
        return button_text
    return f" {button_text} "


class FormulaDialog(TranslatableMixin, QDialog):
    """Small formula editor: bands, raster calculator buttons and a check."""

    def __init__(self, formula: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Formula editor"))
        self.setMinimumWidth(560)
        self.band_combo = _band_combo(self, "nir")
        self.add_band_button = QPushButton(self.tr("Add"), self)
        self.add_band_button.clicked.connect(
            lambda: self.insert(self.band_combo.currentText().strip())
        )
        band_row = QHBoxLayout()
        band_row.addWidget(QLabel(self.tr("Band"), self))
        band_row.addWidget(self.band_combo, 1)
        band_row.addWidget(self.add_band_button)

        operators = QGroupBox(self.tr("Operators"), self)
        grid = QGridLayout(operators)
        grid.setSpacing(4)
        for row, texts in enumerate(CALCULATOR_BUTTONS):
            for col, text in enumerate(texts):
                button = QPushButton(text, operators)
                insert = _insert_text(text)
                button.clicked.connect(lambda _checked=False, t=insert: self.insert(t))
                grid.addWidget(button, row, col)

        self.edit = QPlainTextEdit(formula, self)
        self.edit.setPlaceholderText("(nir - red) / (nir + red)")
        self.edit.setMaximumHeight(80)
        self.status = QLabel(self)
        self.status.setWordWrap(True)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(band_row)
        layout.addWidget(operators)
        layout.addWidget(QLabel(self.tr("Formula"), self))
        layout.addWidget(self.edit)
        layout.addWidget(self.status)
        layout.addWidget(self.buttons)
        self.edit.textChanged.connect(self.check)
        self.check()

    def formula(self) -> str:
        return " ".join(self.edit.toPlainText().split())

    def insert(self, text: str) -> None:
        if text:
            self.edit.insertPlainText(text)
            self.edit.setFocus()

    def check(self) -> str:
        error = check_formula(self.formula())
        self.status.setText(error or self.tr("Valid formula"))
        self.status.setEnabled(not error)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not error)
        return error


class RecipeList(TranslatableMixin, QWidget):
    """Form to add or edit a recipe over the ordered list of that kind."""

    def __init__(self, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.kind = kind
        self.editing_key = ""
        self.title = (
            self.tr("Compositions") if kind == recipes.RGB else self.tr("Indices")
        )
        layout = QVBoxLayout(self)
        self.name_edit = QLineEdit(self)
        if kind == recipes.RGB:
            self._build_composition_form(layout)
        else:
            self._build_index_form(layout)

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
        self.delegate = RecipeDelegate(self.list)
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
        # measured so each tab is as tall as the General tab; the rest scrolls
        rows = VISIBLE_ROWS[kind]
        self.list.setFixedHeight(rows * ROW_HEIGHT + 2 * self.list.frameWidth())
        layout.addWidget(frame)
        layout.addStretch(1)
        self.set_recipes(recipes.load(kind))
        self.clear_form()

    # forms

    def _build_composition_form(self, layout: QVBoxLayout) -> None:
        self.name_edit.setPlaceholderText(self.tr("e.g. False color (NIR, red, green)"))
        layout.addLayout(_field(self.tr("Composition name"), self.name_edit, self))
        self.band_combos = [_band_combo(self) for _ in range(3)]
        row = QHBoxLayout()
        labels = (
            self.tr("Red band (R)"),
            self.tr("Green band (G)"),
            self.tr("Blue band (B)"),
        )
        for label, combo in zip(labels, self.band_combos, strict=True):
            row.addLayout(_field(label, combo, self))
        layout.addLayout(row)

    def _build_index_form(self, layout: QVBoxLayout) -> None:
        self.name_edit.setPlaceholderText("NDVI")
        layout.addLayout(_field(self.tr("Index name"), self.name_edit, self))
        self.formula_edit = QLineEdit(self)
        self.formula_edit.setPlaceholderText("(nir - red) / (nir + red)")
        self.formula_button = QToolButton(self)
        self.formula_button.setIcon(QgsApplication.getThemeIcon("/mIconExpression.svg"))
        self.formula_button.setToolTip(self.tr("Open the formula editor"))
        self.formula_button.clicked.connect(self.open_formula_editor)
        formula_row = QHBoxLayout()
        formula_row.addWidget(self.formula_edit, 1)
        formula_row.addWidget(self.formula_button)
        formula_box = QWidget(self)
        formula_box.setLayout(formula_row)
        formula_row.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(
            _field(
                self.tr("Formula (bands, numbers, operators and parentheses)"),
                formula_box,
                self,
            )
        )
        self.ramp_button = QgsColorRampButton(self, self.tr("Color ramp"))
        self.min_spin = self._spin()
        self.max_spin = self._spin()
        row = QHBoxLayout()
        row.addLayout(_field(self.tr("Color ramp"), self.ramp_button, self), 2)
        row.addLayout(_field(self.tr("Minimum value"), self.min_spin, self), 1)
        row.addLayout(_field(self.tr("Maximum value"), self.max_spin, self), 1)
        layout.addLayout(row)

    def _spin(self) -> QgsDoubleSpinBox:
        spin = QgsDoubleSpinBox(self)
        spin.setRange(-RANGE_LIMIT, RANGE_LIMIT)
        spin.setDecimals(4)
        spin.setSingleStep(0.1)
        return spin

    def open_formula_editor(self) -> None:
        dialog = FormulaDialog(self.formula_edit.text(), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.formula_edit.setText(dialog.formula())

    def fill_form(self, recipe: Recipe) -> None:
        self.name_edit.setText(recipe.name)
        if recipe.is_index:
            self.formula_edit.setText(recipe.formula)
            self.ramp_button.setColorRamp(color_ramp(recipe.ramp))
            self.min_spin.setValue(recipe.minimum)
            self.max_spin.setValue(recipe.maximum)
        else:
            for combo, band in zip(self.band_combos, recipe.bands, strict=False):
                combo.setCurrentText(band)

    def clear_form(self) -> None:
        self.editing_key = ""
        template = (
            Recipe("", self.kind, "", bands=("nir", "red", "green"))
            if self.kind == recipes.RGB
            else Recipe("", self.kind, "")
        )
        self.fill_form(template)
        self.name_edit.clear()
        self.submit_button.setText(self.tr("Add"))
        self.cancel_button.setVisible(False)
        self.message.clear()

    def form_recipe(self) -> Recipe:
        row = self._row_of(self.editing_key)
        base = (
            self.recipe_at(row)
            if row >= 0
            else Recipe(recipes.new_key(), self.kind, "")
        )
        name = self.name_edit.text().strip()
        if self.kind != recipes.INDEX:
            bands = tuple(c.currentText().strip() for c in self.band_combos)
            return replace(base, name=name, bands=bands)
        ramp = self.ramp_button.colorRamp()
        return replace(
            base,
            name=name,
            formula=" ".join(self.formula_edit.text().split()),
            minimum=self.min_spin.value(),
            maximum=self.max_spin.value(),
            ramp=ramp_spec(ramp) if ramp is not None else dict(base.ramp),
        )

    def form_error(self, recipe: Recipe) -> str:
        if not recipe.name:
            return self.tr("Enter the name.")
        if not recipe.is_index:
            if not all(IDENTIFIER.fullmatch(b) for b in recipe.bands):
                return self.tr("Enter the three bands (letters, digits and _).")
            return ""
        error = check_formula(recipe.formula)
        if error:
            return error
        if recipe.minimum >= recipe.maximum:
            return self.tr("The minimum must be less than the maximum.")
        return ""

    def submit(self) -> bool:
        recipe = self.form_recipe()
        error = self.form_error(recipe)
        if error:
            self.message.setText(error)
            return False
        row = self._row_of(self.editing_key)
        if row >= 0:
            self._set(row, recipe)
        else:
            item = QListWidgetItem()
            item.setData(RECIPE_ROLE, recipe)
            self.list.addItem(item)
            row = self.list.count() - 1
            self._update_header()
        self.list.setCurrentRow(row)
        self.clear_form()
        return True

    # list contents

    def set_recipes(self, items: list[Recipe]) -> None:
        self.list.clear()
        for recipe in items:
            item = QListWidgetItem()
            item.setData(RECIPE_ROLE, recipe)
            self.list.addItem(item)
        self._update_header()

    def _update_header(self) -> None:
        self.header.setText(
            f'<b style="color:{HEADER_COLOR}">{self.title} ({self.list.count()})</b>'
        )

    def _row_of(self, key: str) -> int:
        if not key:
            return -1
        return next(
            (r for r in range(self.list.count()) if self.recipe_at(r).key == key), -1
        )

    def recipe_at(self, row: int) -> Recipe:
        return self.list.item(row).data(RECIPE_ROLE)

    def _set(self, row: int, recipe: Recipe) -> None:
        self.list.item(row).setData(RECIPE_ROLE, recipe)

    def recipes(self) -> list[Recipe]:
        return [self.recipe_at(row) for row in range(self.list.count())]

    # actions

    def trigger(self, row: int, action: str) -> None:
        if not 0 <= row < self.list.count():
            return
        recipe = self.recipe_at(row)
        self.list.setCurrentRow(row)
        if action == VISIBLE:
            self._set(row, replace(recipe, visible=not recipe.visible))
        elif action in (UP, DOWN):
            self.move(row, -1 if action == UP else 1)
        elif action == EDIT:
            self.fill_form(recipe)
            self.editing_key = recipe.key
            self.submit_button.setText(self.tr("Update"))
            self.cancel_button.setVisible(True)
            self.message.clear()
            self.name_edit.setFocus()
        elif action == LAST:
            if not recipe.builtin:
                if recipe.key == self.editing_key:
                    self.clear_form()
                self.list.takeItem(row)
                self._update_header()
            elif recipes.is_modified(recipe):
                default = recipes.builtin(self.kind, recipe.key)
                self._set(row, replace(default, visible=recipe.visible))

    def move(self, row: int, step: int) -> None:
        target = row + step
        if not 0 <= target < self.list.count():
            return
        item = self.list.takeItem(row)
        self.list.insertItem(target, item)
        self.list.setCurrentRow(target)

    def restore_all(self) -> None:
        self.clear_form()
        self.set_recipes(recipes.builtin_recipes(self.kind))

    def save(self) -> None:
        recipes.save(self.kind, self.recipes())
