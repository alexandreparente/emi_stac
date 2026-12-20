# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from dataclasses import replace

from qgis.PyQt.QtCore import QRect
from qgis.PyQt.QtWidgets import QListWidget

from emi_stac.core import recipes
from emi_stac.core.formula import check_formula, muparser_expression, qgis_expression
from emi_stac.ui.recipe_delegate import (
    DOWN,
    EDIT,
    LAST,
    UP,
    VISIBLE,
    RecipeDelegate,
)
from emi_stac.ui.recipe_settings import FormulaDialog
from emi_stac.ui.settings_dialog import SettingsDialog


def test_settings_have_general_composition_and_index_tabs():

    dialog = SettingsDialog()
    assert dialog.tabs.count() == 3
    assert dialog.tabs.indexOf(dialog.compositions) == 1
    assert dialog.tabs.indexOf(dialog.indices) == 2
    keys = [r.key for r in dialog.indices.recipes()]
    assert keys[:2] == ["ndvi", "ndwi"]
    dialog.deleteLater()


def test_recipe_list_hides_and_reorders():

    dialog = SettingsDialog()
    indices = dialog.indices
    assert f"({indices.list.count()})" in indices.header.text()
    indices.trigger(0, VISIBLE)  # hide NDVI
    indices.trigger(1, UP)  # NDWI first
    indices.trigger(0, LAST)  # built-ins are not removed
    assert indices.list.count() == len(recipes.builtin_recipes(recipes.INDEX))
    dialog.save()
    visible = [r.key for r in recipes.visible(recipes.INDEX)]
    assert visible[0] == "ndwi"
    assert "ndvi" not in visible
    # restoring the tab brings back the default order and visibility
    dialog.tabs.setCurrentWidget(indices)
    dialog.restore_defaults()
    dialog.save()
    assert recipes.visible(recipes.INDEX)[0].key == "ndvi"
    dialog.deleteLater()


def test_recipe_delegate_actions():

    view = QListWidget()
    delegate = RecipeDelegate(view)
    rect = QRect(0, 0, 400, 34)
    rects = delegate.action_rects(rect)
    assert set(rects) == {LAST, EDIT, DOWN, UP, VISIBLE}
    for name, area in rects.items():
        assert rect.contains(area)
        assert delegate.action_at(rect, area.center()) == name
    assert delegate.action_at(rect, rect.topLeft()) == ""
    ndvi = recipes.builtin(recipes.INDEX, "ndvi")
    assert not delegate.enabled(UP, 0, 3, ndvi)
    assert not delegate.enabled(DOWN, 2, 3, ndvi)
    assert not delegate.enabled(LAST, 1, 3, ndvi)  # locked
    assert delegate.enabled(LAST, 1, 3, replace(ndvi, minimum=0.0))  # restore
    view.deleteLater()


def test_formula_check_uses_the_qgis_parser():

    assert qgis_expression("(nir - red) / sqrt(nir)") == (
        '("nir@1" - "red@1") / sqrt("nir@1")'
    )
    assert check_formula("(nir - red) / (nir + red)") == ""
    assert check_formula("10 * swir22 - 9.8 * swir16 + 2") == ""
    assert check_formula("(nir - red") != ""
    assert check_formula("2 + 3") != ""
    assert check_formula("nir; import os") != ""
    editor = FormulaDialog("(nir - red")
    assert editor.check() != ""
    editor.edit.setPlainText("")
    editor.band_combo.setCurrentText("nir")
    editor.add_band_button.click()
    editor.insert(" - ")
    editor.insert("red")
    assert editor.formula() == "nir - red"
    assert editor.check() == ""
    editor.deleteLater()


def test_if_becomes_a_muparser_ternary():

    assert check_formula("if(nir > 0.3, 1, 0)") == ""
    assert muparser_expression("if(nir > 0.3, if(red = 1, 2, 3), 0) * 2") == (
        "((nir > 0.3) ? (((red == 1) ? (2) : (3))) : (0)) * 2"
    )


def test_forms_add_and_update_recipes():

    dialog = SettingsDialog()
    compositions = dialog.compositions
    count = compositions.list.count()
    compositions.name_edit.setText("Mine")
    for combo, band in zip(
        compositions.band_combos, ("swir22", "nir", "B04"), strict=True
    ):
        combo.setCurrentText(band)
    assert compositions.submit()
    assert compositions.list.count() == count + 1
    added = compositions.recipe_at(count)
    assert (added.name, added.bands) == ("Mine", ("swir22", "nir", "B04"))
    # editing loads the form; submitting updates the same row
    compositions.trigger(count, EDIT)
    assert compositions.submit_button.text() == "Update"
    compositions.name_edit.setText("Mine 2")
    assert compositions.submit()
    assert compositions.list.count() == count + 1
    assert compositions.recipe_at(count).name == "Mine 2"

    indices = dialog.indices
    indices.name_edit.setText("Bad")
    indices.formula_edit.setText("(nir - ")
    assert not indices.submit()
    assert indices.message.text()
    indices.formula_edit.setText("nir / red")
    indices.min_spin.setValue(0)
    indices.max_spin.setValue(5)
    assert indices.submit()
    assert indices.recipe_at(indices.list.count() - 1).formula == "nir / red"
    dialog.deleteLater()


def test_font_awesome_icons_ship_with_their_licence():

    from emi_stac.utils.icons import VENDOR_ICONS_DIR, vendor_icon

    assert (VENDOR_ICONS_DIR / "LICENSE.txt").is_file()
    delegate = RecipeDelegate()
    assert all(not i.isNull() for i in delegate.icons.values())
    assert not vendor_icon("redo").isNull()
