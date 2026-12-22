# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QCoreApplication, Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices

from emi_stac.core.default_providers import register_providers_once
from emi_stac.ui.dock_widget import EmiStacDock
from emi_stac.ui.settings_dialog import SettingsDialog, show_about
from emi_stac.utils import settings
from emi_stac.utils.compat import QAction
from emi_stac.utils.i18n import help_page, install_translator, remove_translator
from emi_stac.utils.icons import plugin_icon

MENU = "&EmiSTAC"


class EmiStacPlugin:
    def __init__(self, iface) -> None:
        self.iface = iface
        self.translator = None
        self.action: QAction | None = None
        self.menu_actions: list[QAction] = []
        self.toolbar = None
        self.dock: EmiStacDock | None = None

    def initGui(self) -> None:
        self.translator = install_translator()
        settings.migrate_old_prefix()
        register_providers_once()
        self.action = QAction(plugin_icon(), "EmiSTAC", self.iface.mainWindow())
        self.action.setCheckable(True)
        self.action.setToolTip(
            QCoreApplication.translate("EmiSTAC", "Search and load STAC imagery")
        )
        self.toolbar = self.iface.addToolBar("EmiSTAC")
        self.toolbar.setObjectName("EmiSTACToolbar")
        self.toolbar.setToolTip("EmiSTAC")
        self.toolbar.addAction(self.action)

        window = self.iface.mainWindow()
        settings_action = QAction(
            QgsApplication.getThemeIcon("/mActionOptions.svg"),
            QCoreApplication.translate("EmiSTAC", "Settings…"),
            window,
        )
        settings_action.triggered.connect(self.show_settings)
        help_action = QAction(
            QgsApplication.getThemeIcon("/mActionHelpContents.svg"),
            QCoreApplication.translate("EmiSTAC", "Help"),
            window,
        )
        help_action.triggered.connect(self.show_help)
        about_action = QAction(
            plugin_icon(), QCoreApplication.translate("EmiSTAC", "About"), window
        )
        about_action.triggered.connect(lambda: show_about(window))
        self.menu_actions = [settings_action, help_action, about_action]
        for action in self.menu_actions:
            self.iface.addPluginToMenu(MENU, action)

        # Created now, hidden: QGIS restores the dock position by objectName
        # right after the plugins load, so the dock must already exist.
        self.dock = EmiStacDock(self.iface, window)
        self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
        self.dock.hide()
        self.dock.setToggleVisibilityAction(self.action)
        self.dock.settingsRequested.connect(self.show_settings)

    def show_settings(self) -> None:
        dialog = SettingsDialog(self.iface.mainWindow())
        accepted = dialog.exec()
        if self.dock is None:
            return
        if accepted:
            self.dock.apply_settings()
        if dialog.providers_restored:
            self.dock.refresh_connections()

    def show_help(self) -> None:
        # qgis.utils.showPluginHelp() builds a "file:file://" URL.
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(help_page())))

    def unload(self) -> None:
        if self.dock is not None:
            self.dock.shutdown()
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
        for action in self.menu_actions:
            self.iface.removePluginMenu(MENU, action)
            action.deleteLater()
        self.menu_actions = []
        if self.action is not None:
            self.action.deleteLater()
            self.action = None
        if self.toolbar is not None:
            # deleting the toolbar also removes it from the main window
            self.toolbar.deleteLater()
            self.toolbar = None
        remove_translator(self.translator)
        self.translator = None
