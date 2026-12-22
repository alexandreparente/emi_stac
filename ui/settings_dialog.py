# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.gui import QgsColorButton, QgsFileWidget
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QMessageBox,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from qgis.utils import pluginMetadata

from emi_stac.core import recipes
from emi_stac.ui.provider_list import ProviderList
from emi_stac.ui.recipe_settings import RecipeList
from emi_stac.utils import settings
from emi_stac.utils.i18n import TranslatableMixin
from emi_stac.utils.icons import plugin_icon


class SettingsDialog(TranslatableMixin, QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("EmiSTAC settings"))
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

        form = self._section(layout, self.tr("Downloads"))
        self.downloads_spin = QSpinBox(self)
        self.downloads_spin.setRange(1, settings.MAX_CONCURRENT_DOWNLOADS)
        self.downloads_spin.setToolTip(
            self.tr(
                "Files downloaded at the same time; the others wait in a queue. "
                "Some providers limit or refuse many connections."
            )
        )
        form.addRow(self.tr("Simultaneous downloads"), self.downloads_spin)

        form = self._section(layout, self.tr("Map"))
        self.borders_check = QCheckBox(self.tr("Transparent black borders"), self)
        self.borders_check.setToolTip(
            self.tr(
                "Pixels that are 0 in the three bands of compositions and "
                "multiband images without nodata are drawn as transparent. "
                "Applies to layers added after the change."
            )
        )
        form.addRow(self.borders_check)  # aligned with the labels
        self.cog_only_check = QCheckBox(
            self.tr("Disable remote access to non-COG images"), self
        )
        self.cog_only_check.setToolTip(
            self.tr(
                "Images the catalog does not declare as COG (Cloud Optimized "
                "GeoTIFF), such as JP2 and plain GeoTIFF, can only be added to "
                "the map after download. Uncheck to open them over the "
                "internet, which can be slow and freeze QGIS."
            )
        )
        form.addRow(self.cog_only_check)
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

        self._section_title(layout, self.tr("Connections"))
        self.providers = ProviderList(self)
        self.providers.restored.connect(self._on_provider_restored)
        layout.addWidget(self.providers)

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
        self.downloads_spin.setValue(settings.max_concurrent_downloads())
        self.borders_check.setChecked(settings.transparent_borders())
        self.cog_only_check.setChecked(settings.remote_cog_only())

    def _section_title(self, layout: QVBoxLayout, title: str) -> None:
        label = QLabel(f"<b>{title}</b>", self)
        if layout.count():
            layout.addSpacing(8)
        layout.addWidget(label)

    def _section(self, layout: QVBoxLayout, title: str) -> QFormLayout:
        """Bold section title over a form, with no frame around it."""
        self._section_title(layout, title)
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

    def _on_provider_restored(self, _name: str) -> None:
        self.providers_restored = True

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
        self.downloads_spin.setValue(settings.DEFAULT_CONCURRENT_DOWNLOADS)
        self.borders_check.setChecked(settings.DEFAULT_TRANSPARENT_BORDERS)
        self.cog_only_check.setChecked(settings.DEFAULT_REMOTE_COG_ONLY)

    def save(self) -> None:
        settings.set_cache_dir(
            self.cache_widget.filePath().strip() or settings.default_cache_dir()
        )
        settings.set_footprint_color(self.footprint_button.color())
        settings.set_selected_color(self.selected_button.color())
        settings.set_page_size(self.page_size_spin.value())
        settings.set_max_concurrent_downloads(self.downloads_spin.value())
        settings.set_transparent_borders(self.borders_check.isChecked())
        settings.set_remote_cog_only(self.cog_only_check.isChecked())
        self.compositions.save()
        self.indices.save()

    def accept(self) -> None:
        self.save()
        super().accept()


PACKAGE = __package__.split(".")[0]


def _metadata(key: str) -> str:
    value = pluginMetadata(PACKAGE, key)
    return "" if value == "__error__" else value


def show_about(parent: QWidget | None = None) -> None:
    links = " · ".join(
        f'<a href="{url}">{label}</a>'
        for url, label in (
            (
                _metadata("homepage"),
                QCoreApplication.translate("EmiSTAC", "Home page"),
            ),
            (
                _metadata("tracker"),
                QCoreApplication.translate("EmiSTAC", "Report a problem"),
            ),
        )
        if url
    )
    description = QCoreApplication.translate(
        "EmiSTAC", "Search, preview, download and load images from STAC catalogs."
    )
    credits_text = QCoreApplication.translate(
        "EmiSTAC", "Built on QGIS, GDAL and the STAC specification."
    )
    text = (
        f"<h3>EmiSTAC {_metadata('version')}</h3>"
        f"<p>{description}</p>"
        f"<p><b>{QCoreApplication.translate('EmiSTAC', 'Author')}:</b> "
        f"{_metadata('author')}<br>"
        f"<b>{QCoreApplication.translate('EmiSTAC', 'License')}:</b> "
        "GNU GPL v3 or later</p>"
        f"<p>{credits_text}</p>"
        f"<p>{links}</p>"
    )
    QMessageBox.about(
        parent, QCoreApplication.translate("EmiSTAC", "About EmiSTAC"), text
    )
