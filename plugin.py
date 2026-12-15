# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-2.0-or-later

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QCoreApplication, Qt

from emi_stac.core.default_providers import register_providers_once
from emi_stac.ui.dock_widget import EmiStacDock
from emi_stac.ui.settings_dialog import SettingsDialog, show_about
from emi_stac.utils.compat import QAction
from emi_stac.utils.i18n import install_translator, remove_translator
from emi_stac.utils.icons import plugin_icon

MENU = "&emiSTAC"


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
        register_providers_once()
        self.action = QAction(plugin_icon(), "emiSTAC", self.iface.mainWindow())
        self.action.setCheckable(True)
        self.action.setToolTip(
            QCoreApplication.translate("emiSTAC", "Search and load STAC imagery")
        )
        self.action.toggled.connect(self._toggle_dock)
        self.toolbar = self.iface.addToolBar("EmiSTAC")
        self.toolbar.setObjectName("EmiSTACToolbar")
        self.toolbar.setToolTip("EmiSTAC")
        self.toolbar.addAction(self.action)
        self.iface.addPluginToWebMenu(MENU, self.action)

        window = self.iface.mainWindow()
        settings_action = QAction(
            QgsApplication.getThemeIcon("/mActionOptions.svg"),
            QCoreApplication.translate("emiSTAC", "Settings…"),
            window,
        )
        settings_action.triggered.connect(self.show_settings)
        about_action = QAction(
            plugin_icon(), QCoreApplication.translate("emiSTAC", "About"), window
        )
        about_action.triggered.connect(lambda: show_about(window))
        self.menu_actions = [settings_action, about_action]
        for action in self.menu_actions:
            self.iface.addPluginToMenu(MENU, action)

    def show_settings(self) -> None:
        dialog = SettingsDialog(self.iface.mainWindow())
        accepted = dialog.exec()
        if self.dock is None:
            return
        if accepted:
            self.dock.apply_settings()
        if dialog.providers_restored:
            self.dock.refresh_connections()

    def _ensure_dock(self) -> EmiStacDock:
        if self.dock is None:
            self.dock = EmiStacDock(self.iface, self.iface.mainWindow())
            self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
            self.dock.visibilityChanged.connect(self._sync_action)
        return self.dock

    def _toggle_dock(self, checked: bool) -> None:  # noqa: FBT001
        dock = self._ensure_dock()
        dock.setUserVisible(checked)

    def _sync_action(self, visible: bool) -> None:  # noqa: FBT001
        if self.action is not None and self.dock is not None:
            self.action.blockSignals(True)
            self.action.setChecked(visible or self.dock.isUserVisible())
            self.action.blockSignals(False)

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
            self.iface.removePluginWebMenu(MENU, self.action)
            self.action.deleteLater()
            self.action = None
        if self.toolbar is not None:
            # deleting the toolbar also removes it from the main window
            self.toolbar.deleteLater()
            self.toolbar = None
        remove_translator(self.translator)
        self.translator = None
