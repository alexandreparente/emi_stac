# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-2.0-or-later

from qgis.gui import QgsColorButton, QgsFileWidget
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from emi_stac.core.default_providers import DEFAULT_PROVIDERS, add_missing_providers
from emi_stac.utils import settings
from emi_stac.utils.i18n import TranslatableMixin
from emi_stac.utils.icons import plugin_icon
from emi_stac.utils.metadata import plugin_metadata


class SettingsDialog(TranslatableMixin, QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("emiSTAC settings"))
        self.setWindowIcon(plugin_icon())
        self.setMinimumWidth(480)
        self.providers_restored = False

        storage = QGroupBox(self.tr("Storage"), self)
        storage_form = QFormLayout(storage)
        self.cache_widget = QgsFileWidget(storage)
        self.cache_widget.setStorageMode(QgsFileWidget.StorageMode.GetDirectory)
        self.cache_widget.setDialogTitle(self.tr("Cache folder"))
        self.cache_widget.setToolTip(
            self.tr(
                "Images downloaded only to be shown on the map and the VRT files "
                "of compositions and indices are kept here."
            )
        )
        storage_form.addRow(self.tr("Cache folder"), self.cache_widget)

        colors = QGroupBox(self.tr("Map"), self)
        colors_form = QFormLayout(colors)
        self.footprint_button = self._color_button(
            settings.DEFAULT_FOOTPRINT_COLOR, self.tr("Footprint color")
        )
        self.selected_button = self._color_button(
            settings.DEFAULT_SELECTED_COLOR, self.tr("Selected image color")
        )
        colors_form.addRow(self.tr("Footprint color"), self.footprint_button)
        colors_form.addRow(self.tr("Selected image color"), self.selected_button)

        search = QGroupBox(self.tr("Search"), self)
        search_form = QFormLayout(search)
        self.page_size_spin = QSpinBox(search)
        self.page_size_spin.setRange(1, settings.MAX_PAGE_SIZE)
        self.page_size_spin.setToolTip(
            self.tr("Number of images loaded in the list per page")
        )
        search_form.addRow(self.tr("Images per page"), self.page_size_spin)

        connections_group = QGroupBox(self.tr("Connections"), self)
        connections_layout = QVBoxLayout(connections_group)
        self.providers_button = QPushButton(
            self.tr("Restore default providers"), connections_group
        )
        self.providers_button.setToolTip(
            "\n".join(name for name, _url in DEFAULT_PROVIDERS)
        )
        self.providers_button.clicked.connect(self.restore_providers)
        connections_layout.addWidget(self.providers_button)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.RestoreDefaults,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(
            self.restore_defaults
        )

        layout = QVBoxLayout(self)
        for group in (storage, colors, search, connections_group):
            layout.addWidget(group)
        layout.addStretch(1)
        layout.addWidget(buttons)

        self.cache_widget.setFilePath(settings.cache_dir())
        self.footprint_button.setColor(settings.footprint_color())
        self.selected_button.setColor(settings.selected_color())
        self.page_size_spin.setValue(settings.page_size())

    def _color_button(self, default, title: str) -> QgsColorButton:
        button = QgsColorButton(self, title)
        button.setDefaultColor(default)
        button.setShowNoColor(False)
        button.setAllowOpacity(False)
        return button

    def restore_providers(self) -> None:
        """Add the missing default connections; existing ones are kept."""
        added = add_missing_providers()
        self.providers_restored = bool(added)
        text = (
            self.tr("Connections added: {names}.").format(names=", ".join(added))
            if added
            else self.tr("All default providers are already configured.")
        )
        QMessageBox.information(self, self.tr("Default providers"), text)

    def restore_defaults(self) -> None:
        self.cache_widget.setFilePath(settings.default_cache_dir())
        self.footprint_button.setToDefaultColor()
        self.selected_button.setToDefaultColor()
        self.page_size_spin.setValue(settings.DEFAULT_PAGE_SIZE)

    def save(self) -> None:
        settings.set_cache_dir(
            self.cache_widget.filePath().strip() or settings.default_cache_dir()
        )
        settings.set_footprint_color(self.footprint_button.color())
        settings.set_selected_color(self.selected_button.color())
        settings.set_page_size(self.page_size_spin.value())

    def accept(self) -> None:
        self.save()
        super().accept()


def show_about(parent: QWidget | None = None) -> None:
    meta = plugin_metadata()
    links = " · ".join(
        f'<a href="{url}">{label}</a>'
        for url, label in (
            (
                meta.get("homepage", ""),
                QCoreApplication.translate("emiSTAC", "Home page"),
            ),
            (
                meta.get("tracker", ""),
                QCoreApplication.translate("emiSTAC", "Report a problem"),
            ),
        )
        if url
    )
    description = QCoreApplication.translate(
        "emiSTAC", "Search, preview, download and load images from STAC catalogs."
    )
    credits_text = QCoreApplication.translate(
        "emiSTAC", "Built on QGIS, GDAL and the STAC specification."
    )
    text = (
        f"<h3>emiSTAC {meta.get('version', '')}</h3>"
        f"<p>{description}</p>"
        f"<p><b>{QCoreApplication.translate('emiSTAC', 'Author')}:</b> "
        f"{meta.get('author', '')}<br>"
        f"<b>{QCoreApplication.translate('emiSTAC', 'License')}:</b> "
        "GNU GPL v2 or later</p>"
        f"<p>{credits_text}</p>"
        f"<p>{links}</p>"
    )
    QMessageBox.about(
        parent, QCoreApplication.translate("emiSTAC", "About emiSTAC"), text
    )
