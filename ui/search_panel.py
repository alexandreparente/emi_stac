# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-2.0-or-later

from datetime import datetime, time, timezone

from qgis.core import QgsGeometry, QgsMapLayerProxyModel, QgsProject, QgsRectangle
from qgis.gui import QgsDateEdit, QgsMapLayerComboBox, QgsMapToolExtent
from qgis.PyQt.QtCore import QDate, Qt, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QCompleter,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from emi_stac.models.collection import Collection
from emi_stac.models.search_params import SearchParams
from emi_stac.ui.widgets.cloud_cover_slider import CloudCoverSlider
from emi_stac.utils.geometry import extent_to_bbox, geometries_to_geojson
from emi_stac.utils.i18n import TranslatableMixin
from emi_stac.utils.icons import icon

AOI_CANVAS = "canvas"
AOI_LAYER = "layer"
AOI_SELECTION = "selection"
AOI_DRAWN = "drawn"
AOI_NONE = "none"
DEFAULT_LIMIT = 50


def flat_button(name: str, tooltip: str, parent: QWidget) -> QToolButton:
    button = QToolButton(parent)
    button.setIcon(icon(name))
    button.setToolTip(tooltip)
    button.setAutoRaise(True)
    return button


class SearchPanel(TranslatableMixin, QWidget):
    """Connection, collection, period, clouds and area of interest."""

    connectionChanged = pyqtSignal(str)
    collectionChanged = pyqtSignal(str)
    refreshRequested = pyqtSignal()
    newConnectionRequested = pyqtSignal()
    searchRequested = pyqtSignal()
    cancelRequested = pyqtSignal()

    def __init__(self, iface, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.canvas = iface.mapCanvas()
        self.limit = DEFAULT_LIMIT
        self._searching = False
        self._drawn_extent: QgsRectangle | None = None
        self._drawn_crs = None
        self._map_tool: QgsMapToolExtent | None = None
        self._previous_tool = None
        self._build()

    def _build(self) -> None:
        expanding = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        row = QHBoxLayout()
        self.connection_combo = QComboBox(self)
        self.connection_combo.setSizePolicy(expanding)
        self.connection_combo.setToolTip(self.tr("STAC connections configured in QGIS"))
        self.refresh_button = flat_button(
            "refresh", self.tr("Refresh connections"), self
        )
        self.new_button = flat_button(
            "add",
            self.tr("New connection (opens the STAC page of the Data Source Manager)"),
            self,
        )
        row.addWidget(self.connection_combo)
        row.addWidget(self.refresh_button)
        row.addWidget(self.new_button)
        layout.addLayout(row)

        self.collection_combo = QComboBox(self)
        self.collection_combo.setSizePolicy(expanding)
        self.collection_combo.setEditable(True)
        self.collection_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        completer = self.collection_combo.completer()
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.collection_combo.lineEdit().setPlaceholderText(self.tr("Collection"))
        layout.addWidget(self.collection_combo)

        row = QHBoxLayout()
        self.start_edit = self._date_edit(QDate.currentDate().addMonths(-1))
        self.end_edit = self._date_edit(QDate.currentDate())
        row.addWidget(self.start_edit)
        row.addWidget(QLabel(self.tr("to"), self))
        row.addWidget(self.end_edit)
        layout.addLayout(row)

        row = QHBoxLayout()
        cloud_icon = QLabel(self)
        cloud_icon.setPixmap(icon("cloud").pixmap(18, 18))
        cloud_icon.setToolTip(self.tr("Maximum cloud cover"))
        self.cloud_slider = CloudCoverSlider(self)
        self.cloud_slider.setToolTip(self.tr("Maximum cloud cover"))
        row.addWidget(cloud_icon)
        row.addWidget(self.cloud_slider)
        layout.addLayout(row)

        row = QHBoxLayout()
        self.aoi_combo = QComboBox(self)
        self.aoi_combo.setSizePolicy(expanding)
        for label, key in (
            (self.tr("Current map extent"), AOI_CANVAS),
            (self.tr("Layer extent"), AOI_LAYER),
            (self.tr("Selected features"), AOI_SELECTION),
            (self.tr("Draw on map"), AOI_DRAWN),
            (self.tr("Anywhere"), AOI_NONE),
        ):
            self.aoi_combo.addItem(label, key)
        self.draw_button = flat_button("draw", self.tr("Draw a rectangle"), self)
        self.draw_button.setVisible(False)
        self.search_button = QPushButton(icon("search"), self.tr("Search"), self)
        self.search_button.setDefault(True)
        row.addWidget(self.aoi_combo)
        row.addWidget(self.draw_button)
        row.addWidget(self.search_button)
        layout.addLayout(row)

        self.layer_combo = QgsMapLayerComboBox(self)
        self.layer_combo.setVisible(False)
        layout.addWidget(self.layer_combo)
        self.aoi_label = QLabel(self)
        self.aoi_label.setWordWrap(True)
        self.aoi_label.setVisible(False)
        layout.addWidget(self.aoi_label)

        self.connection_combo.currentIndexChanged.connect(
            lambda _i: self.connectionChanged.emit(self.current_connection())
        )
        self.collection_combo.currentIndexChanged.connect(
            lambda _i: self.collectionChanged.emit(self.current_collection())
        )
        self.refresh_button.clicked.connect(self.refreshRequested)
        self.new_button.clicked.connect(self.newConnectionRequested)
        self.aoi_combo.currentIndexChanged.connect(self._on_aoi_changed)
        self.draw_button.clicked.connect(self._start_drawing)
        self.search_button.clicked.connect(self._on_search_clicked)

    def _date_edit(self, date: QDate) -> QgsDateEdit:
        edit = QgsDateEdit(self)
        edit.setAllowNull(True)
        edit.setCalendarPopup(True)
        edit.setDate(date)
        edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        edit.setToolTip(self.tr("Leave empty for an open interval"))
        return edit

    # connections and collections

    def set_connections(self, names: list[str], current: str) -> None:
        self.connection_combo.blockSignals(True)
        self.connection_combo.clear()
        self.connection_combo.addItems(names)
        index = self.connection_combo.findText(current) if current else -1
        self.connection_combo.setCurrentIndex(max(index, 0) if names else -1)
        self.connection_combo.blockSignals(False)

    def current_connection(self) -> str:
        return self.connection_combo.currentText()

    def set_collections(self, collections: list[Collection], current: str) -> None:
        self.collection_combo.blockSignals(True)
        self.collection_combo.clear()
        for collection in collections:
            self.collection_combo.addItem(collection.display_name, collection.id)
            self.collection_combo.setItemData(
                self.collection_combo.count() - 1,
                f"{collection.id}\n{collection.description[:300]}",
                Qt.ItemDataRole.ToolTipRole,
            )
        index = self.collection_combo.findData(current)
        self.collection_combo.setCurrentIndex(max(index, 0) if collections else -1)
        self.collection_combo.blockSignals(False)
        self.collectionChanged.emit(self.current_collection())

    def current_collection(self) -> str:
        index = self.collection_combo.currentIndex()
        if index < 0 or self.collection_combo.currentText() != (
            self.collection_combo.itemText(index)
        ):
            return ""
        return self.collection_combo.itemData(index) or ""

    # area of interest

    def aoi_mode(self) -> str:
        return self.aoi_combo.currentData()

    def set_aoi_mode(self, mode: str) -> None:
        index = self.aoi_combo.findData(mode)
        if index >= 0:
            self.aoi_combo.setCurrentIndex(index)

    def _on_aoi_changed(self, *_args) -> None:
        mode = self.aoi_mode()
        self.layer_combo.setVisible(mode in (AOI_LAYER, AOI_SELECTION))
        self.layer_combo.setFilters(
            QgsMapLayerProxyModel.Filter.VectorLayer
            if mode == AOI_SELECTION
            else QgsMapLayerProxyModel.Filter.All
        )
        self.draw_button.setVisible(mode == AOI_DRAWN)
        self._update_aoi_label()
        if mode == AOI_DRAWN and self._drawn_extent is None:
            self._start_drawing()

    def _update_aoi_label(self) -> None:
        bbox = self._drawn_bbox() if self.aoi_mode() == AOI_DRAWN else None
        text = ""
        if self.aoi_mode() == AOI_DRAWN:
            text = (
                "bbox: " + ", ".join(f"{v:.4f}" for v in bbox)
                if bbox
                else self.tr("Draw a rectangle on the map.")
            )
        self.aoi_label.setText(text)
        self.aoi_label.setVisible(bool(text))

    def _start_drawing(self) -> None:
        if self._map_tool is None:
            self._map_tool = QgsMapToolExtent(self.canvas)
            self._map_tool.extentChanged.connect(self._on_extent_drawn)
        if self.canvas.mapTool() != self._map_tool:
            self._previous_tool = self.canvas.mapTool()
        self.canvas.setMapTool(self._map_tool)

    def _on_extent_drawn(self, extent: QgsRectangle) -> None:
        if extent.isEmpty():
            return
        self._drawn_extent = QgsRectangle(extent)
        self._drawn_crs = self.canvas.mapSettings().destinationCrs()
        self._map_tool.clearRubberBand()
        if self._previous_tool is not None:
            self.canvas.setMapTool(self._previous_tool)
        else:
            self.canvas.unsetMapTool(self._map_tool)
        self._update_aoi_label()

    def _drawn_bbox(self) -> list[float] | None:
        if self._drawn_extent is None:
            return None
        return extent_to_bbox(self._drawn_extent, self._drawn_crs)

    def area(self) -> tuple[list[float] | None, dict | None, str]:
        """(bbox, intersects, error message)."""
        mode = self.aoi_mode()
        project = QgsProject.instance()
        if mode == AOI_CANVAS:
            crs = self.canvas.mapSettings().destinationCrs()
            return extent_to_bbox(self.canvas.extent(), crs, project), None, ""
        if mode == AOI_DRAWN:
            bbox = self._drawn_bbox()
            error = "" if bbox else self.tr("Draw a rectangle on the map first.")
            return bbox, None, error
        if mode == AOI_NONE:
            return None, None, ""
        layer = self.layer_combo.currentLayer()
        if layer is None:
            return None, None, self.tr("Choose a layer.")
        if mode == AOI_LAYER:
            return extent_to_bbox(layer.extent(), layer.crs(), project), None, ""
        geometries = [QgsGeometry(f.geometry()) for f in layer.selectedFeatures()]
        geojson = geometries_to_geojson(geometries, layer.crs(), project)
        if geojson is None:
            return None, None, self.tr("Select at least one feature in the layer.")
        return None, geojson, ""

    # parameters

    def date_range(self) -> tuple[datetime | None, datetime | None]:
        start = end = None
        if not self.start_edit.isNull():
            day = self.start_edit.date().toPyDate()
            start = datetime.combine(day, time.min, tzinfo=timezone.utc)
        if not self.end_edit.isNull():
            day = self.end_edit.date().toPyDate()
            end = datetime.combine(day, time(23, 59, 59), tzinfo=timezone.utc)
        return start, end

    def params(self) -> tuple[SearchParams | None, str]:
        collection = self.current_collection()
        if not collection:
            return None, self.tr("Choose a collection.")
        bbox, intersects, error = self.area()
        if error:
            return None, error
        start, end = self.date_range()
        if start and end and start > end:
            return None, self.tr("The start date is after the end date.")
        cloud = self.cloud_slider.max_cloud() if self.cloud_slider.isEnabled() else None
        return (
            SearchParams(
                collections=[collection],
                bbox=bbox,
                intersects=intersects,
                start=start,
                end=end,
                max_cloud=cloud,
                limit=self.limit,
            ),
            "",
        )

    def set_cloud_enabled(self, enabled: bool) -> None:  # noqa: FBT001
        self.cloud_slider.setEnabled(enabled)

    def set_searching(self, searching: bool) -> None:  # noqa: FBT001
        self._searching = searching
        self.search_button.setText(
            self.tr("Cancel") if searching else self.tr("Search")
        )

    def _on_search_clicked(self) -> None:
        if self._searching:
            self.cancelRequested.emit()
        else:
            self.searchRequested.emit()

    def unload(self) -> None:
        if self._map_tool is not None:
            self.canvas.unsetMapTool(self._map_tool)
            self._map_tool.deleteLater()
            self._map_tool = None
