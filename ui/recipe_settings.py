# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Settings tabs where the user chooses the compositions and indices."""

from dataclasses import replace

from qgis.core import QgsApplication
from qgis.gui import QgsColorRampButton, QgsDoubleSpinBox
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from emi_stac.core import recipes
from emi_stac.core.formula import check_formula
from emi_stac.core.recipes import IDENTIFIER, Recipe, color_ramp, ramp_spec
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
OPERATORS = ("+", "-", "*", "/", "^", "(", ")", ",")
FORMULA_FUNCTIONS = ("sqrt", "abs", "ln", "log10", "min", "max")
RANGE_LIMIT = 1e6


def _band_combo(parent: QWidget, value: str) -> QComboBox:
    combo = QComboBox(parent)
    combo.setEditable(True)
    combo.addItems(COMMON_BANDS)
    combo.setCurrentText(value)
    return combo


class CompositionDialog(TranslatableMixin, QDialog):
    """Name and the three bands painted in red, green and blue."""

    def __init__(self, recipe: Recipe, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.recipe = recipe
        self.setWindowTitle(self.tr("Composition"))
        self.name_edit = QLineEdit(recipe.name, self)
        self.name_edit.setPlaceholderText(self.tr("e.g. False color (NIR, red, green)"))
        bands = (*recipe.bands, "", "", "")[:3]
        self.band_combos = [_band_combo(self, band) for band in bands]
        form = QFormLayout()
        form.addRow(self.tr("Name"), self.name_edit)
        for label, combo in zip(
            (
                self.tr("Red band (R)"),
                self.tr("Green band (G)"),
                self.tr("Blue band (B)"),
            ),
            self.band_combos,
            strict=True,
        ):
            form.addRow(label, combo)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def result_recipe(self) -> Recipe:
        return replace(
            self.recipe,
            name=self.name_edit.text().strip(),
            bands=tuple(c.currentText().strip() for c in self.band_combos),
        )

    def accept(self) -> None:
        recipe = self.result_recipe()
        if not recipe.name:
            error = self.tr("Enter the name of the composition.")
        elif not all(IDENTIFIER.fullmatch(b) for b in recipe.bands):
            error = self.tr("Enter the three bands (letters, digits and _).")
        else:
            error = ""
        if error:
            QMessageBox.warning(self, self.windowTitle(), error)
            return
        super().accept()


class FormulaEditor(TranslatableMixin, QWidget):
    """Formula line with band, operator and function buttons, checked as typed."""

    def __init__(self, formula: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.edit = QLineEdit(formula, self)
        self.edit.setPlaceholderText("(nir - red) / (nir + red)")
        self.bands = QListWidget(self)
        self.bands.addItems(COMMON_BANDS)
        self.bands.setToolTip(self.tr("Double-click a band to insert it"))
        self.bands.setMaximumHeight(120)
        self.bands.itemDoubleClicked.connect(lambda item: self.insert(item.text()))
        grid = QGridLayout()
        grid.setSpacing(2)
        for i, text in enumerate(OPERATORS + FORMULA_FUNCTIONS):
            button = QToolButton(self)
            button.setText(text)
            button.setMinimumWidth(36)
            insert = f"{text}(" if text in FORMULA_FUNCTIONS else f" {text} "
            if text in "(),":
                insert = text
            button.clicked.connect(lambda _checked=False, s=insert: self.insert(s))
            grid.addWidget(button, i // 7, i % 7)
        self.status = QLabel(self)
        self.status.setWordWrap(True)
        tools = QHBoxLayout()
        tools.addWidget(self.bands, 1)
        tools.addLayout(grid)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.edit)
        layout.addLayout(tools)
        layout.addWidget(self.status)
        self.edit.textChanged.connect(self.check)
        self.check()

    def formula(self) -> str:
        return self.edit.text().strip()

    def insert(self, text: str) -> None:
        self.edit.insert(text)
        self.edit.setFocus()

    def check(self) -> str:
        error = check_formula(self.formula())
        self.status.setText(error or self.tr("Valid formula"))
        self.status.setEnabled(not error)
        return error


class IndexDialog(TranslatableMixin, QDialog):
    """Name, formula, colour ramp and the range painted by the ramp."""

    def __init__(self, recipe: Recipe, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.recipe = recipe
        self.setWindowTitle(self.tr("Index"))
        self.setMinimumWidth(520)
        self.name_edit = QLineEdit(recipe.name, self)
        self.name_edit.setPlaceholderText("NDVI")
        self.title_edit = QLineEdit(recipe.title, self)
        self.title_edit.setPlaceholderText(
            self.tr("e.g. Normalized Difference Vegetation Index")
        )
        self.formula_editor = FormulaEditor(recipe.formula, self)
        self.ramp_button = QgsColorRampButton(self, self.tr("Color ramp"))
        self.ramp_button.setColorRamp(color_ramp(recipe.ramp))
        self.min_spin = self._spin(recipe.minimum)
        self.max_spin = self._spin(recipe.maximum)
        range_row = QHBoxLayout()
        range_row.addWidget(self.min_spin)
        range_row.addWidget(QLabel(self.tr("to"), self))
        range_row.addWidget(self.max_spin)
        form = QFormLayout()
        form.addRow(self.tr("Name"), self.name_edit)
        form.addRow(self.tr("Full name"), self.title_edit)
        form.addRow(self.tr("Formula"), self.formula_editor)
        form.addRow(self.tr("Color ramp"), self.ramp_button)
        form.addRow(self.tr("Range"), range_row)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _spin(self, value: float) -> QgsDoubleSpinBox:
        spin = QgsDoubleSpinBox(self)
        spin.setRange(-RANGE_LIMIT, RANGE_LIMIT)
        spin.setDecimals(4)
        spin.setSingleStep(0.1)
        spin.setValue(value)
        return spin

    def result_recipe(self) -> Recipe:
        ramp = self.ramp_button.colorRamp()
        return replace(
            self.recipe,
            name=self.name_edit.text().strip(),
            title=self.title_edit.text().strip(),
            formula=self.formula_editor.formula(),
            minimum=self.min_spin.value(),
            maximum=self.max_spin.value(),
            ramp=ramp_spec(ramp) if ramp is not None else dict(self.recipe.ramp),
        )

    def accept(self) -> None:
        recipe = self.result_recipe()
        error = self.formula_editor.check()
        if not recipe.name:
            error = self.tr("Enter the name of the index.")
        elif not error and recipe.minimum >= recipe.maximum:
            error = self.tr("The minimum must be less than the maximum.")
        if error:
            QMessageBox.warning(self, self.windowTitle(), error)
            return
        super().accept()


class RecipeList(TranslatableMixin, QWidget):
    """Ordered list of one kind of recipe; checked ones show in the details."""

    def __init__(self, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.kind = kind
        hint = QLabel(
            self.tr(
                "Checked items are offered in the image details, in this order. "
                "Built-in items can be edited and restored."
            ),
            self,
        )
        hint.setWordWrap(True)
        self.list = QListWidget(self)
        self.list.itemDoubleClicked.connect(lambda _item: self.edit_current())
        self.list.currentRowChanged.connect(self._update_buttons)

        self.add_button = QPushButton(self.tr("Add…"), self)
        self.edit_button = QPushButton(self.tr("Edit…"), self)
        self.remove_button = QPushButton(self.tr("Remove"), self)
        self.restore_button = QPushButton(self.tr("Restore default"), self)
        self.up_button = QPushButton(self.tr("Move up"), self)
        self.down_button = QPushButton(self.tr("Move down"), self)
        self.add_button.clicked.connect(self.add)
        self.edit_button.clicked.connect(self.edit_current)
        self.remove_button.clicked.connect(self.remove_current)
        self.restore_button.clicked.connect(self.restore_current)
        self.up_button.clicked.connect(lambda: self.move_current(-1))
        self.down_button.clicked.connect(lambda: self.move_current(1))
        buttons = QVBoxLayout()
        for button in (
            self.add_button,
            self.edit_button,
            self.remove_button,
            self.restore_button,
            self.up_button,
            self.down_button,
        ):
            buttons.addWidget(button)
        buttons.addStretch(1)

        row = QHBoxLayout()
        row.addWidget(self.list, 1)
        row.addLayout(buttons)
        layout = QVBoxLayout(self)
        layout.addWidget(hint)
        layout.addLayout(row)
        self.set_recipes(recipes.load(kind))

    # list contents

    def set_recipes(self, items: list[Recipe]) -> None:
        self.list.clear()
        for recipe in items:
            self.list.addItem(self._item(recipe))
        self.list.setCurrentRow(0)
        self._update_buttons()

    def _item(self, recipe: Recipe) -> QListWidgetItem:
        item = QListWidgetItem()
        self._fill(item, recipe)
        return item

    def _fill(self, item: QListWidgetItem, recipe: Recipe) -> None:
        summary = (
            recipe.formula
            if recipe.is_index
            else "R {} · G {} · B {}".format(*recipe.bands)
        )
        text = f"{recipe.name} — {summary}"
        if recipes.is_modified(recipe):
            text += " " + self.tr("(edited)")
        item.setText(text)
        item.setToolTip(recipe.tooltip())
        item.setData(Qt.ItemDataRole.UserRole, recipe)
        item.setFlags(
            Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
            | Qt.ItemFlag.ItemIsUserCheckable
        )
        item.setCheckState(
            Qt.CheckState.Checked if recipe.visible else Qt.CheckState.Unchecked
        )
        item.setIcon(
            QgsApplication.getThemeIcon("/locked.svg")
            if recipe.builtin
            else QgsApplication.getThemeIcon("/mActionEditTable.svg")
        )

    def recipe_at(self, row: int) -> Recipe:
        item = self.list.item(row)
        recipe = item.data(Qt.ItemDataRole.UserRole)
        return replace(recipe, visible=item.checkState() == Qt.CheckState.Checked)

    def recipes(self) -> list[Recipe]:
        return [self.recipe_at(row) for row in range(self.list.count())]

    # actions

    def _edit(self, recipe: Recipe) -> Recipe | None:
        dialog_class = IndexDialog if recipe.is_index else CompositionDialog
        dialog = dialog_class(recipe, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.result_recipe()

    def add(self) -> None:
        template = Recipe(
            recipes.new_key(),
            self.kind,
            "",
            bands=("nir", "red", "green") if self.kind == recipes.RGB else (),
        )
        recipe = self._edit(template)
        if recipe is not None:
            self.list.addItem(self._item(recipe))
            self.list.setCurrentRow(self.list.count() - 1)

    def edit_current(self) -> None:
        row = self.list.currentRow()
        if row < 0:
            return
        recipe = self._edit(self.recipe_at(row))
        if recipe is not None:
            self._fill(self.list.item(row), recipe)
            self._update_buttons()

    def remove_current(self) -> None:
        row = self.list.currentRow()
        if row >= 0 and not self.recipe_at(row).builtin:
            self.list.takeItem(row)
            self._update_buttons()

    def restore_current(self) -> None:
        row = self.list.currentRow()
        if row < 0:
            return
        current = self.recipe_at(row)
        default = recipes.builtin(self.kind, current.key)
        if default is not None:
            self._fill(self.list.item(row), replace(default, visible=current.visible))
            self._update_buttons()

    def move_current(self, step: int) -> None:
        row = self.list.currentRow()
        target = row + step
        if row < 0 or not 0 <= target < self.list.count():
            return
        item = self.list.takeItem(row)
        self.list.insertItem(target, item)
        self.list.setCurrentRow(target)

    def restore_all(self) -> None:
        self.set_recipes(recipes.builtin_recipes(self.kind))

    def save(self) -> None:
        recipes.save(self.kind, self.recipes())

    def _update_buttons(self) -> None:
        row = self.list.currentRow()
        selected = row >= 0
        recipe = self.recipe_at(row) if selected else None
        self.edit_button.setEnabled(selected)
        self.remove_button.setEnabled(bool(recipe and not recipe.builtin))
        self.restore_button.setEnabled(bool(recipe and recipes.is_modified(recipe)))
        self.up_button.setEnabled(row > 0)
        self.down_button.setEnabled(selected and row < self.list.count() - 1)
