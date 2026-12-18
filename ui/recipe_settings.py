# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Settings tabs where the user chooses the compositions and indices."""

from dataclasses import replace

from qgis.gui import QgsColorRampButton, QgsDoubleSpinBox
from qgis.PyQt.QtGui import QPalette
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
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
from emi_stac.ui.recipe_delegate import (
    DOWN,
    EDIT,
    LAST,
    RECIPE_ROLE,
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
OPERATORS = ("+", "-", "*", "/", "^", "(", ")", ",")
FORMULA_FUNCTIONS = ("sqrt", "abs", "ln", "log10", "min", "max")
RANGE_LIMIT = 1e6
HEADER_COLOR = "#1f5fbf"  # same blue as the plugin icons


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
    """Ordered list of one kind of recipe, each row with its action icons."""

    def __init__(self, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.kind = kind
        self.title = (
            self.tr("Compositions") if kind == recipes.RGB else self.tr("Indices")
        )
        hint = QLabel(
            self.tr(
                "Items marked with the eye are offered in the image details, "
                "in this order."
            ),
            self,
        )
        hint.setWordWrap(True)
        self.header = QLabel(self)
        self.header.setObjectName("recipeHeader")
        self.header.setMargin(8)
        self.header.setAutoFillBackground(True)
        self.header.setBackgroundRole(QPalette.ColorRole.Button)
        self.list = QListWidget(self)
        self.list.setMouseTracking(True)
        self.list.setUniformItemSizes(True)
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
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        frame_layout.addWidget(self.header)
        frame_layout.addWidget(self.list)

        self.add_button = QPushButton(self.tr("Add…"), self)
        self.add_button.clicked.connect(self.add)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.add_button)
        layout = QVBoxLayout(self)
        layout.addWidget(hint)
        layout.addWidget(frame, 1)
        layout.addLayout(buttons)
        self.set_recipes(recipes.load(kind))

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
            edited = self._edit(recipe)
            if edited is not None:
                self._set(row, edited)
        elif action == LAST:
            if not recipe.builtin:
                self.list.takeItem(row)
                self._update_header()
            elif recipes.is_modified(recipe):
                default = recipes.builtin(self.kind, recipe.key)
                self._set(row, replace(default, visible=recipe.visible))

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
            item = QListWidgetItem()
            item.setData(RECIPE_ROLE, recipe)
            self.list.addItem(item)
            self.list.setCurrentRow(self.list.count() - 1)
            self._update_header()

    def move(self, row: int, step: int) -> None:
        target = row + step
        if not 0 <= target < self.list.count():
            return
        item = self.list.takeItem(row)
        self.list.insertItem(target, item)
        self.list.setCurrentRow(target)

    def restore_all(self) -> None:
        self.set_recipes(recipes.builtin_recipes(self.kind))

    def save(self) -> None:
        recipes.save(self.kind, self.recipes())
