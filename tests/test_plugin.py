# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import re
from pathlib import Path

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtGui import QDesktopServices
from qgis.testing.mocked import get_iface

from emi_stac import classFactory
from emi_stac.ui.search_panel import SearchPanel
from emi_stac.utils import settings
from emi_stac.utils.i18n import HELP_DIR, install_translator, remove_translator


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


def test_help_opens_in_the_interface_language(monkeypatch):
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", opened.append)
    store = QgsSettings()
    previous = store.value("locale/userLocale", "")
    plugin = classFactory(get_iface())
    try:
        for locale, folder in (("pt_BR", "pt_BR"), ("en_US", "en"), ("fr", "en")):
            store.setValue("locale/userLocale", locale)
            plugin.show_help()
            page = Path(opened[-1].toLocalFile())
            assert page.parts[-3:] == ("help", folder, "index.html")
            assert page.is_file()
    finally:
        store.setValue("locale/userLocale", previous)


def test_help_links_and_images_exist():
    pages = list(HELP_DIR.glob("*/*.html"))
    assert pages
    for page in pages:
        html = page.read_text(encoding="utf-8")
        for link in re.findall(r'(?:href|src)="([^"#?]+)', html):
            if "://" not in link:
                assert (page.parent / link).is_file(), f"{page}: {link}"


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


def test_search_on_an_empty_map_asks_for_an_area(tmp_path):

    from osgeo import gdal
    from qgis.core import QgsRasterLayer

    from emi_stac.ui.search_panel import AOI_CANVAS

    panel = SearchPanel(get_iface())
    panel.aoi_combo.setCurrentIndex(panel.aoi_combo.findData(AOI_CANVAS))
    canvas = panel.canvas
    canvas.setLayers([])
    bbox, _intersects, error = panel.area()
    assert bbox is None
    assert "empty" in error

    path = str(tmp_path / "base.tif")
    ds = gdal.GetDriverByName("GTiff").Create(path, 10, 10, 1)
    ds.SetGeoTransform([-40, 1, 0, -5, 0, -1])
    ds = None
    layer = QgsRasterLayer(path, "base")
    canvas.setLayers([layer])
    canvas.setDestinationCrs(layer.crs())
    canvas.setExtent(layer.extent())
    bbox, _intersects, error = panel.area()
    assert error == ""
    assert bbox is not None
    canvas.setLayers([])
