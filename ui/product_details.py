# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import json

from qgis.core import QgsApplication, QgsFileUtils
from qgis.gui import QgsCodeEditorJson, QgsCollapsibleGroupBox
from qgis.PyQt.QtCore import QLocale, QSize, Qt, pyqtSignal
from qgis.PyQt.QtGui import QFont, QFontDatabase, QImage, QPixmap
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from emi_stac.core.asset_service import download_first, format_label
from emi_stac.core.composites import available_products, product_assets
from emi_stac.core.recipes import Recipe
from emi_stac.models.asset import Asset
from emi_stac.models.item import Item
from emi_stac.ui.result_delegate import platform_label
from emi_stac.utils.compat import QAction
from emi_stac.utils.i18n import TranslatableMixin
from emi_stac.utils.icons import icon

PREVIEW_HEIGHT = 260
GRID_COLUMNS = 2
MAX_VALUE_CHARS = 500


def _value_text(value) -> str:
    text = (
        json.dumps(value, ensure_ascii=False)
        if isinstance(value, (dict, list))
        else str(value)
    )
    return text if len(text) <= MAX_VALUE_CHARS else text[:MAX_VALUE_CHARS] + "…"


def asset_tooltip(asset: Asset) -> str:
    lines = [asset.title or asset.key, asset.description, asset.media_type]
    if asset.size is not None:
        lines.append(QgsFileUtils.representFileSize(asset.size))
    if asset.gsd:
        lines.append(f"{asset.gsd:g} m")
    if asset.roles:
        lines.append(", ".join(asset.roles))
    return "\n".join(line for line in lines if line)


class JsonDialog(TranslatableMixin, QDialog):
    def __init__(self, title: str, data: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(700, 600)
        editor = QgsCodeEditorJson(self)
        editor.setText(json.dumps(data, indent=2, ensure_ascii=False))
        editor.setReadOnly(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(editor)
        layout.addWidget(buttons)


class CheckGroup(TranslatableMixin, QgsCollapsibleGroupBox):
    """Collapsible grid of checkboxes with a muted format label."""

    changed = pyqtSignal()

    def __init__(
        self, title: str, hint: str = "", parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.base_title = title
        layout = QVBoxLayout(self)
        if hint:
            hint_label = QLabel(hint, self)
            hint_label.setEnabled(False)
            layout.addWidget(hint_label)
        # Collapsing hides only the children present at that time, so the
        # cells live in a fixed container; else they draw over the next groups.
        self.content = QWidget(self)
        self.grid = QGridLayout(self.content)
        self.grid.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.content)
        for col in range(GRID_COLUMNS):
            self.grid.setColumnStretch(col, 1)
        self.boxes: list[tuple[QCheckBox, object]] = []

    def set_entries(self, entries: list[tuple[str, str, str, object]]) -> None:
        """entries: (label, format, tooltip, payload)."""
        while self.grid.count():
            widget = self.grid.takeAt(0).widget()
            if widget is not None:
                widget.deleteLater()
        self.boxes = []
        for i, (label, fmt, tooltip, payload) in enumerate(entries):
            row, col = divmod(i, GRID_COLUMNS)
            # the format sits right after its own label, not across the cell
            cell = QWidget(self.content)
            cell_layout = QHBoxLayout(cell)
            cell_layout.setContentsMargins(0, 0, 0, 0)
            cell_layout.setSpacing(4)
            box = QCheckBox(label, cell)
            box.setToolTip(tooltip)
            box.toggled.connect(self.changed)
            fmt_label = QLabel(fmt, cell)
            fmt_label.setEnabled(False)
            cell_layout.addWidget(box)
            cell_layout.addWidget(fmt_label)
            cell_layout.addStretch(1)
            self.grid.addWidget(cell, row, col)
            self.boxes.append((box, payload))
        self.setTitle(f"{self.base_title} ({len(entries)})")
        self.setVisible(bool(entries))

    def checked(self) -> list:
        return [payload for box, payload in self.boxes if box.isChecked()]

    def clear_checks(self) -> None:
        for box, _payload in self.boxes:
            box.setChecked(False)


class ProductDetails(TranslatableMixin, QWidget):
    backRequested = pyqtSignal()
    downloadRequested = pyqtSignal(object, list)
    addRequested = pyqtSignal(object, list, list)
    zoomRequested = pyqtSignal(object)
    copyUrlRequested = pyqtSignal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.item: Item | None = None

        top = QHBoxLayout()
        self.back_button = QToolButton(self)
        self.back_button.setIcon(icon("back"))
        self.back_button.setAutoRaise(True)
        self.back_button.setToolTip(self.tr("Back to the list"))
        self.title_label = QLabel(self)
        self.title_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.title_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.more_button = QToolButton(self)
        self.more_button.setIcon(icon("more"))
        self.more_button.setAutoRaise(True)
        self.more_button.setToolTip(self.tr("More actions"))
        self.more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more_button.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        menu = QMenu(self.more_button)
        self.zoom_action = QAction(
            QgsApplication.getThemeIcon("/mActionZoomToLayer.svg"),
            self.tr("Zoom to footprint"),
            menu,
        )
        self.copy_action = QAction(
            QgsApplication.getThemeIcon("/mActionEditCopy.svg"),
            self.tr("Copy item URL"),
            menu,
        )
        self.json_action = QAction(self.tr("Show STAC JSON"), menu)
        for action in (self.zoom_action, self.copy_action, self.json_action):
            menu.addAction(action)
        self.more_button.setMenu(menu)
        top.addWidget(self.back_button)
        top.addWidget(self.title_label, 1)
        top.addWidget(self.more_button)

        self.preview_label = QLabel(self)
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setFrameShape(QFrame.Shape.StyledPanel)
        self.preview_label.setFixedHeight(PREVIEW_HEIGHT)
        self.preview_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )

        self.images_group = CheckGroup(
            self.tr("Images"), self.tr("Available from the provider"), self
        )
        self.compositions_group = CheckGroup(
            self.tr("Compositions"), self.tr("Built on the fly as VRT"), self
        )
        self.indices_group = CheckGroup(
            self.tr("Indices"), self.tr("Band formulas, built as VRT"), self
        )
        self.resources_group = CheckGroup(self.tr("Resources"), parent=self)
        for group in (
            self.compositions_group,
            self.indices_group,
            self.resources_group,
        ):
            group.setCollapsed(True)

        self.details_group = QgsCollapsibleGroupBox(self.tr("Details"), self)
        form = QFormLayout(self.details_group)
        self.detail_labels = {}
        for key, label in (
            ("date", self.tr("Date")),
            ("clouds", self.tr("Clouds")),
            ("collection", self.tr("Collection")),
            ("satellite", self.tr("Satellite")),
            ("scene", self.tr("Scene")),
        ):
            value = QLabel("-", self.details_group)
            value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            caption = QLabel(label, self.details_group)
            bold = QFont(caption.font())
            bold.setBold(True)
            caption.setFont(bold)
            form.addRow(caption, value)
            self.detail_labels[key] = value
        self.detail_labels["scene"].setFont(
            QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        )

        self.properties_group = QgsCollapsibleGroupBox(self.tr("All properties"), self)
        self.properties_group.setCollapsed(True)
        self.properties_table = QTableWidget(0, 2, self.properties_group)
        self.properties_table.setHorizontalHeaderLabels(
            [self.tr("Key"), self.tr("Value")]
        )
        self.properties_table.verticalHeader().setVisible(False)
        self.properties_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.properties_table.setMinimumHeight(200)
        self.extensions_label = QLabel(self.properties_group)
        self.extensions_label.setWordWrap(True)
        props_layout = QVBoxLayout(self.properties_group)
        props_layout.addWidget(self.properties_table)
        props_layout.addWidget(self.extensions_label)

        content = QWidget(self)
        sections = QVBoxLayout(content)
        sections.setContentsMargins(0, 0, 0, 0)
        for widget in (
            self.images_group,
            self.compositions_group,
            self.indices_group,
            self.resources_group,
            self.details_group,
            self.properties_group,
        ):
            sections.addWidget(widget)
        sections.addStretch(1)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)

        footer = QHBoxLayout()
        self.selected_label = QLabel(self)
        self.download_button = QPushButton(self.tr("Download"), self)
        self.add_button = QPushButton(self.tr("Add to map"), self)
        self.add_button.setDefault(True)
        footer.addWidget(self.selected_label, 1)
        footer.addWidget(self.download_button)
        footer.addWidget(self.add_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.preview_label)
        layout.addWidget(scroll, 1)
        layout.addLayout(footer)

        for group in self.check_groups:
            group.changed.connect(self._update_selection)
        self.back_button.clicked.connect(self.backRequested)
        self.zoom_action.triggered.connect(lambda: self.zoomRequested.emit(self.item))
        self.copy_action.triggered.connect(
            lambda: self.copyUrlRequested.emit(self.item)
        )
        self.json_action.triggered.connect(self._show_json)
        self.download_button.clicked.connect(self._emit_download)
        self.add_button.clicked.connect(self._emit_add)
        self._update_selection()

    @property
    def check_groups(self) -> tuple[CheckGroup, ...]:
        return (
            self.images_group,
            self.compositions_group,
            self.indices_group,
            self.resources_group,
        )

    def set_item(self, item: Item, collection_title: str = "") -> None:
        self.item = item
        bold = f"<b>{item.id}</b>"
        self.title_label.setText(bold)
        self.title_label.setToolTip(item.id)
        assets = [a for a in item.assets.values() if a.href]
        # Rasters are listed under Images; everything else is a resource.
        images = sorted((a for a in assets if a.is_raster), key=lambda a: a.key)
        resources = [a for a in assets if not a.is_raster]
        self.images_group.set_entries(
            [(a.key, format_label(a), asset_tooltip(a), a) for a in images]
        )
        self.resources_group.set_entries(
            [(a.key, format_label(a), asset_tooltip(a), a) for a in resources]
        )
        self._set_products(item)
        self._set_details(item, collection_title)
        self._set_properties(item)
        self._update_selection()
        self.set_preview(None)

    def _set_details(self, item: Item, collection_title: str) -> None:
        acquired = item.acquired
        locale = QLocale()
        date = (
            locale.toString(acquired.date(), QLocale.FormatType.LongFormat)
            + acquired.strftime(", %H:%M UTC")
            if acquired
            else "-"
        )
        cloud = item.cloud_cover
        satellite = " · ".join(
            p
            for p in (platform_label(item.platform), " ".join(item.instruments).upper())
            if p
        )
        values = {
            "date": date,
            "clouds": locale.toString(cloud, "f", 1) + "%"
            if cloud is not None
            else "-",
            "collection": collection_title or item.collection,
            "satellite": satellite or "-",
            "scene": item.id,
        }
        for key, text in values.items():
            self.detail_labels[key].setText(text)

    def _set_properties(self, item: Item) -> None:
        table = self.properties_table
        table.setRowCount(0)
        for key in sorted(item.properties):
            row = table.rowCount()
            table.insertRow(row)
            table.setItem(row, 0, QTableWidgetItem(key))
            text = _value_text(item.properties[key])
            value = QTableWidgetItem(text)
            value.setToolTip(text)
            table.setItem(row, 1, value)
        table.resizeColumnToContents(0)
        extensions = "<br>".join(item.stac_extensions) or "-"
        self.extensions_label.setText(
            f"<b>{self.tr('STAC extensions')}</b><br>{extensions}"
        )
        self.copy_action.setEnabled(bool(item.self_href))

    def set_preview(self, image: QImage | None) -> None:
        if image is None or image.isNull():
            self.preview_label.setPixmap(QPixmap())
            self.preview_label.setText(self.tr("No preview available"))
            return
        size = QSize(max(1, self.preview_label.width()), PREVIEW_HEIGHT)
        pixmap = QPixmap.fromImage(image).scaled(
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.preview_label.setPixmap(pixmap)

    def _set_products(self, item: Item) -> None:
        compositions, indices = available_products(item)
        self.compositions_group.set_entries(
            [(p.name, "VRT", p.tooltip(), p) for p in compositions]
        )
        self.indices_group.set_entries(
            [(p.name, "VRT", p.tooltip(), p) for p in indices]
        )

    def refresh_products(self) -> None:
        """Offer the compositions and indices chosen in the settings again."""
        if self.item is not None:
            self._set_products(self.item)
            self._update_selection()

    def selected_assets(self) -> list[Asset]:
        return self.images_group.checked() + self.resources_group.checked()

    def selected_products(self) -> list[Recipe]:
        return self.compositions_group.checked() + self.indices_group.checked()

    def _update_selection(self) -> None:
        count = len(self.selected_assets()) + len(self.selected_products())
        self.selected_label.setText(self.tr("{n} selected").format(n=count))
        self.download_button.setEnabled(count > 0)
        blocked = self._download_first()
        self.add_button.setEnabled(count > 0 and not blocked)
        self.add_button.setToolTip(
            self.tr(
                "Not optimized for remote access (non-COG): {keys}. Use Download "
                "to add the selection to the map."
            ).format(keys=", ".join(a.key for a in blocked))
            if blocked
            else ""
        )

    def _download_first(self) -> list[Asset]:
        if self.item is None:
            return []
        assets = self.selected_assets()
        for product in self.selected_products():
            assets += [a for a in product_assets(self.item, product) if a not in assets]
        return download_first(self.item, assets)

    def refresh_actions(self) -> None:
        self._update_selection()

    def _emit_download(self) -> None:
        if self.item is not None:
            self.downloadRequested.emit(
                self.item, self.selected_assets() + self.selected_products()
            )

    def _emit_add(self) -> None:
        if self.item is not None:
            self.addRequested.emit(
                self.item, self.selected_assets(), self.selected_products()
            )

    def _show_json(self) -> None:
        if self.item is not None:
            JsonDialog(self.item.id, self.item.raw, self).exec()
