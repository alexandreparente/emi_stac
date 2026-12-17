# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.PyQt.QtCore import Qt

from emi_stac.core import recipes
from emi_stac.core.formula import check_formula, qgis_expression
from emi_stac.ui.recipe_settings import FormulaEditor
from emi_stac.ui.settings_dialog import SettingsDialog


def test_settings_have_general_composition_and_index_tabs():

    dialog = SettingsDialog()
    titles = [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())]
    assert titles == ["General", "Compositions", "Indices"]
    keys = [r.key for r in dialog.indices.recipes()]
    assert keys[:2] == ["ndvi", "ndwi"]
    dialog.deleteLater()


def test_recipe_list_hides_and_reorders():

    dialog = SettingsDialog()
    indices = dialog.indices
    indices.list.item(0).setCheckState(Qt.CheckState.Unchecked)  # NDVI
    indices.list.setCurrentRow(1)  # NDWI
    indices.move_current(-1)
    indices.list.setCurrentRow(0)
    assert not indices.remove_button.isEnabled()  # built-ins stay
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


def test_formula_check_uses_the_qgis_parser():

    assert qgis_expression("(nir - red) / sqrt(nir)") == (
        '("nir@1" - "red@1") / sqrt("nir@1")'
    )
    assert check_formula("(nir - red) / (nir + red)") == ""
    assert check_formula("10 * swir22 - 9.8 * swir16 + 2") == ""
    assert check_formula("(nir - red") != ""
    assert check_formula("2 + 3") != ""
    assert check_formula("nir; import os") != ""
    editor = FormulaEditor("(nir - red")
    assert editor.check() != ""
    editor.edit.setText("")
    editor.insert("nir")
    editor.insert(" - ")
    editor.insert("red")
    assert editor.formula() == "nir - red"
    assert editor.check() == ""
    editor.deleteLater()
