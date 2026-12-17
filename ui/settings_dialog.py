# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.gui import QgsColorButton, QgsFileWidget
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from emi_stac.core import recipes
from emi_stac.core.default_providers import DEFAULT_PROVIDERS, add_missing_providers
from emi_stac.ui.recipe_settings import RecipeList
from emi_stac.utils import settings
from emi_stac.utils.i18n import TranslatableMixin
from emi_stac.utils.icons import plugin_icon
from emi_stac.utils.metadata import plugin_metadata


class SettingsDialog(TranslatableMixin, QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("emiSTAC settings"))
        self.setWindowIcon(plugin_icon())
        self.setMinimumWidth(560)
        self.providers_restored = False

        self.tabs = QTabWidget(self)
        general = QWidget(self.tabs)
        layout = QVBoxLayout(general)

        form = self._section(layout, self.tr("Storage"))
        self.cache_widget = QgsFileWidget(self)
        self.cache_widget.setStorageMode(QgsFileWidget.StorageMode.GetDirectory)
        self.cache_widget.setDialogTitle(self.tr("Cache folder"))
        self.cache_widget.setToolTip(
            self.tr(
                "Images downloaded only to be shown on the map and the VRT files "
                "of compositions and indices are kept here."
            )
        )
        form.addRow(self.tr("Cache folder"), self.cache_widget)

        form = self._section(layout, self.tr("Map"))

        self.footprint_button = self._color_button(
            settings.DEFAULT_FOOTPRINT_COLOR, self.tr("Footprint color")
        )
        self.selected_button = self._color_button(
            settings.DEFAULT_SELECTED_COLOR, self.tr("Selected image color")
        )
        form.addRow(self.tr("Footprint color"), self.footprint_button)
        form.addRow(self.tr("Selected image color"), self.selected_button)

        form = self._section(layout, self.tr("Search"))

        self.page_size_spin = QSpinBox(self)
        self.page_size_spin.setRange(1, settings.MAX_PAGE_SIZE)
        self.page_size_spin.setToolTip(
            self.tr("Number of images loaded in the list per page")
        )
        form.addRow(self.tr("Images per page"), self.page_size_spin)

        form = self._section(layout, self.tr("Connections"))

        self.providers_button = QPushButton(self.tr("Restore default providers"), self)
        self.providers_button.setToolTip(
            "\n".join(name for name, _url in DEFAULT_PROVIDERS)
        )
        self.providers_button.clicked.connect(self.restore_providers)
        form.addRow(self.providers_button)

        layout.addStretch(1)
        self.compositions = RecipeList(recipes.RGB, self.tabs)
        self.indices = RecipeList(recipes.INDEX, self.tabs)
        self.tabs.addTab(general, self.tr("General"))
        self.tabs.addTab(self.compositions, self.tr("Compositions"))
        self.tabs.addTab(self.indices, self.tr("Indices"))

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

        main = QVBoxLayout(self)
        main.addWidget(self.tabs)
        main.addWidget(buttons)

        self.cache_widget.setFilePath(settings.cache_dir())
        self.footprint_button.setColor(settings.footprint_color())
        self.selected_button.setColor(settings.selected_color())
        self.page_size_spin.setValue(settings.page_size())

    def _section(self, layout: QVBoxLayout, title: str) -> QFormLayout:
        """Bold section title over a form, with no frame around it."""
        label = QLabel(f"<b>{title}</b>", self)
        if layout.count():
            layout.addSpacing(8)
        layout.addWidget(label)
        form = QFormLayout()
        form.setContentsMargins(12, 0, 0, 0)
        layout.addLayout(form)
        return form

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
        """Defaults of the open tab only."""
        current = self.tabs.currentWidget()
        if isinstance(current, RecipeList):
            current.restore_all()
            return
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
        self.compositions.save()
        self.indices.save()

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
        "GNU GPL v3 or later</p>"
        f"<p>{credits_text}</p>"
        f"<p>{links}</p>"
    )
    QMessageBox.about(
        parent, QCoreApplication.translate("emiSTAC", "About emiSTAC"), text
    )
