# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QCoreApplication
from qgis.testing.mocked import get_iface

from emi_stac import classFactory
from emi_stac.ui.search_panel import SearchPanel
from emi_stac.utils import settings
from emi_stac.utils.i18n import install_translator, remove_translator


def test_plugin_lifecycle():
    iface = get_iface()
    plugin = classFactory(iface)
    plugin.initGui()
    iface.addToolBar.assert_called_once_with("EmiSTAC")
    toolbar = plugin.toolbar
    toolbar.addAction.assert_called_once_with(plugin.action)
    # created hidden at load, so QGIS can restore its saved position
    assert plugin.dock is not None
    assert plugin.dock.objectName() == "EmiStacDock"
    iface.addDockWidget.assert_called_once()
    assert not plugin.action.isChecked()
    plugin.action.setChecked(True)
    plugin.unload()
    assert plugin.dock is None
    toolbar.deleteLater.assert_called_once()


def test_pt_br_translation():
    settings = QgsSettings()
    previous = settings.value("locale/userLocale", "")
    settings.setValue("locale/userLocale", "pt_BR")
    translator = install_translator()
    try:
        assert translator is not None
        assert QCoreApplication.translate("SearchPanel", "Search") == "Buscar"
        assert QCoreApplication.translate("EmiSTAC", "Natural color") == "Cor natural"
        panel = SearchPanel(get_iface())
        assert panel.search_button.text() == "Buscar"
    finally:
        remove_translator(translator)
        settings.setValue("locale/userLocale", previous)


def test_settings_move_to_the_new_prefix():

    store = QgsSettings()
    store.remove("EmiSTAC/migrated")
    store.setValue("emiSTAC/search/limit", 123)
    store.remove("EmiSTAC/search/limit")
    try:
        settings.migrate_old_prefix()
        assert settings.page_size() == 123
        store.setValue("EmiSTAC/search/limit", 7)
        settings.migrate_old_prefix()  # only once
        assert settings.page_size() == 7
    finally:
        store.remove("emiSTAC/search/limit")
        store.remove("EmiSTAC/search/limit")
