# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""EmiSTAC dock: search page with result cards and a details page."""

import html
from collections.abc import Callable
from pathlib import Path

from qgis.core import Qgis, QgsApplication, QgsFileUtils
from qgis.gui import QgsDockWidget
from qgis.PyQt.QtCore import QSize, QTimer, QUrl, pyqtSignal
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QStyle,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from emi_stac.core import access, connections, recipes
from emi_stac.core.asset_service import (
    can_load,
    destination_path,
    local_copy,
    needs_download_to_load,
    safe_name,
)
from emi_stac.core.composites import natural_color, product_assets
from emi_stac.core.download_service import DownloadManager, DownloadRequest
from emi_stac.core.layers import (
    FootprintLayer,
    Highlighter,
    SlowRaster,
    add_layer,
    gdal_path,
    needs_local_copy,
)
from emi_stac.core.queryables import (
    Queryable,
    condition_from_dict,
    condition_to_dict,
)
from emi_stac.core.recipes import Recipe
from emi_stac.core.search_service import sort_items
from emi_stac.core.session import StacSession
from emi_stac.core.storage import apply_storage, needs_credentials
from emi_stac.core.thumbnail_loader import ThumbnailLoader
from emi_stac.core.url_signing import needs_refresh
from emi_stac.models.asset import Asset
from emi_stac.models.catalog import CloudFilterMode, ItemPage
from emi_stac.models.item import Item
from emi_stac.models.search_params import Condition, SortOrder
from emi_stac.tasks.base_task import TaskRegistry
from emi_stac.tasks.download_task import start_download_task
from emi_stac.tasks.layer_task import LayerTask
from emi_stac.tasks.sign_task import SignTask
from emi_stac.tasks.vrt_task import VrtTask
from emi_stac.ui.filter_dialog import FilterDialog, describe
from emi_stac.ui.product_details import ProductDetails
from emi_stac.ui.result_delegate import THUMB_SIZE
from emi_stac.ui.results_model import ResultsModel
from emi_stac.ui.results_view import ResultsView
from emi_stac.ui.search_panel import (
    SEARCH_ID,
    SEARCH_LOCATION,
    SEARCH_TEXT,
    SearchPanel,
)
from emi_stac.ui.widgets.notice_panel import NoticeCard, NoticePanel
from emi_stac.utils import settings
from emi_stac.utils.authentication import (
    ConnectionAuth,
    is_s3_auth,
    register_gdal_credentials,
    s3_keys,
)
from emi_stac.utils.compat import QAction, QActionGroup
from emi_stac.utils.i18n import TranslatableMixin
from emi_stac.utils.icons import icon, plugin_icon

PAGE_SEARCH = 0
PAGE_DETAILS = 1
MESSAGE_SECONDS = 6
CANCEL_AFTER_MS = 5000
PREVIEW_PIXELS = 600


class EmiStacDock(TranslatableMixin, QgsDockWidget):
    settingsRequested = pyqtSignal()

    def __init__(self, iface, parent=None) -> None:
        super().__init__(parent)
        self.iface = iface
        self.setObjectName("EmiStacDock")
        self.setWindowTitle("EmiSTAC")
        self.setWindowIcon(plugin_icon())

        self.registry = TaskRegistry(self)
        self.session = StacSession(self.registry, self)
        self.thumbnails = ThumbnailLoader(parent=self)
        self.previews = ThumbnailLoader(max_concurrent=2, cache_size=20, parent=self)
        self.downloads = DownloadManager(
            settings.max_concurrent_downloads(),
            settings.inactivity_timeout_s(),
            start_download_task,
            self,
            prepare=self._prepare_download,
        )
        self.footprints = FootprintLayer(settings.footprint_color())
        self.highlighter = Highlighter(iface.mapCanvas(), settings.selected_color())
        self._pending_load: dict[str, tuple[Item, Asset]] = {}
        # Compositions and indices waiting for their bands: (what adds it,
        # download keys still missing). A band can be in several of them.
        self._pending_products: list[tuple[Callable[[], None], set[str]]] = []
        self._downloads_card: NoticeCard | None = None
        self._closed = False
        self._matched: int | None = None  # images found by the search
        self._urls_renewed = False
        self._vrt_dir: Path | None = None
        self._shown_once = False
        self._build()
        self._connect()

    @property
    def vrt_dir(self) -> Path:
        return self._vrt_dir or Path(settings.cache_dir()) / "vrt"

    @vrt_dir.setter
    def vrt_dir(self, path: Path) -> None:
        self._vrt_dir = path

    # layout

    def _build(self) -> None:
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(0, 0, 0, 0)
        container = QWidget(self)
        container.setLayout(main_layout)

        main_layout.setSpacing(0)
        main_layout.addWidget(self._build_toolbar(container))

        frame = QFrame(container)
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)
        main_layout.addWidget(frame)

        self.stack = QStackedWidget(frame)
        layout.addWidget(self.stack, 1)
        self.notice = NoticePanel(frame)
        layout.addWidget(self.notice)

        page = QWidget(self.stack)
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(4)
        self.search_panel = SearchPanel(self.iface, page)
        page_layout.addWidget(self.search_panel)
        self.count_label = QLabel(page)
        page_layout.addWidget(self.count_label)
        self.model = ResultsModel(self.thumbnails, self)
        self.view = ResultsView(page)
        self.view.setModel(self.model)
        page_layout.addWidget(self.view, 1)
        self.more_button = QPushButton(self.tr("Load more images"), page)
        self.more_button.setVisible(False)
        page_layout.addWidget(self.more_button)
        self.stack.addWidget(page)

        self.details = ProductDetails(self.stack)
        self.stack.addWidget(self.details)
        self.setWidget(container)
        self._set_count(None)

        last = settings.last_search()
        self.search_panel.cloud_slider.setValue(last["max_cloud"])
        self.search_panel.set_aoi_mode(last["aoi_mode"])
        self.set_search_mode(SEARCH_LOCATION)

    def _build_toolbar(self, parent: QWidget) -> QToolBar:
        self.toolbar = QToolBar(parent)
        self.toolbar.setObjectName("EmiStacDockToolbar")
        side = self.style().pixelMetric(QStyle.PixelMetric.PM_SmallIconSize)
        self.toolbar.setIconSize(QSize(side, side))
        self.new_connection_action = self.toolbar.addAction(
            icon("add"),
            self.tr("New connection (opens the STAC page of the Data Source Manager)"),
        )
        self.footprints_action = self.toolbar.addAction(
            icon("footprint"), self.tr("Footprints on map")
        )
        self.footprints_action.setCheckable(True)
        self.toolbar.addSeparator()
        self.toolbar.addWidget(self._build_mode_button(self.toolbar))
        self.toolbar.addWidget(self._build_sort_button(self.toolbar))
        self.toolbar.addWidget(self._build_filter_button(self.toolbar))
        self.toolbar.addSeparator()
        self.settings_action = self.toolbar.addAction(
            QgsApplication.getThemeIcon("/mActionOptions.svg"), self.tr("Settings…")
        )
        return self.toolbar

    def _mode_labels(self) -> dict[str, tuple[str, str]]:
        return {
            SEARCH_LOCATION: ("search_location", self.tr("Search by location")),
            SEARCH_ID: ("search_id", self.tr("Search by exact id")),
            SEARCH_TEXT: ("search_like", self.tr("Search by part of the id")),
        }

    def _build_mode_button(self, parent: QWidget) -> QToolButton:
        # Shows the icon of the chosen mode, like Select by Location in QGIS.
        self.mode_button = QToolButton(parent)
        self.mode_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.mode_button)
        group = QActionGroup(menu)
        self.mode_actions: dict[str, QAction] = {}
        for mode, (name, label) in self._mode_labels().items():
            action = menu.addAction(icon(name), label)
            action.setCheckable(True)
            group.addAction(action)
            action.triggered.connect(lambda _c, mode=mode: self.set_search_mode(mode))
            self.mode_actions[mode] = action
        self.mode_button.setMenu(menu)
        self._id_like = True  # set from the capabilities of the catalog
        self._check_id_like = False
        return self.mode_button

    def search_mode(self) -> str:
        # The toolbar is built before the search panel.
        panel = getattr(self, "search_panel", None)
        return panel.search_mode() if panel else SEARCH_LOCATION

    def set_search_mode(self, mode: str) -> None:
        self.search_panel.set_search_mode(mode)
        mode = self.search_panel.search_mode()
        name, label = self._mode_labels()[mode]
        self.mode_actions[mode].setChecked(True)
        self.mode_button.setIcon(icon(name))
        self.mode_button.setToolTip(label)
        self._update_filter_button()

    def _sort_labels(self) -> dict[SortOrder, str]:
        return {
            SortOrder.NEWEST: self.tr("Newest first"),
            SortOrder.OLDEST: self.tr("Oldest first"),
            SortOrder.LEAST_CLOUDY: self.tr("Least cloudy first"),
        }

    def _build_sort_button(self, parent: QWidget) -> QToolButton:
        self.sort_button = QToolButton(parent)
        self.sort_button.setIcon(icon("short"))
        self.sort_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.sort_button)
        group = QActionGroup(menu)
        self.sort_actions: dict[SortOrder, QAction] = {}
        for order, label in self._sort_labels().items():
            action = menu.addAction(label)
            action.setCheckable(True)
            group.addAction(action)
            action.triggered.connect(lambda _c, order=order: self._set_sort(order))
            self.sort_actions[order] = action
        self.sort_actions[settings.sort_order()].setChecked(True)
        self.sort_button.setMenu(menu)
        self._local_sort: SortOrder | None = None
        self._update_sort_tooltip()
        return self.sort_button

    def sort_order(self) -> SortOrder:
        """Chosen order; least cloudy falls back to newest without cloud cover."""
        order = settings.sort_order()
        if order == SortOrder.LEAST_CLOUDY and not self.sort_actions[order].isEnabled():
            return SortOrder.NEWEST
        return order

    def _set_sort(self, order: SortOrder) -> None:
        if order == settings.sort_order():
            return
        settings.set_sort_order(order)
        self._update_sort_tooltip()
        if self.model.rowCount():
            self.search()

    def _update_sort_tooltip(self) -> None:
        text = self.tr("Sort results: {order}").format(
            order=self._sort_labels()[self.sort_order()]
        )
        if self._local_sort is not None:
            text += "\n" + self.tr(
                "The catalog does not sort; only the loaded images are sorted."
            )
        self.sort_button.setToolTip(text)

    def _build_filter_button(self, parent: QWidget) -> QToolButton:
        self.filter_button = QToolButton(parent)
        self.filter_button.setIcon(icon("filter"))
        # Pressed while filters are active.
        self.filter_button.setCheckable(True)
        self.filter_button.clicked.connect(self._show_filters)
        self._queryables: list[Queryable] | None = []
        self._filter_dialog: FilterDialog | None = None
        self._update_filter_button()
        return self.filter_button

    def _filter_key(self) -> str:
        connection = self.session.connection
        collection = self.search_panel.current_collection()
        if connection is None or not collection:
            return ""
        return f"{connection.url}|{collection}"

    def active_filters(self) -> list[Condition]:
        """Saved filters of the collection that its queryables still offer."""
        if not self._queryables:
            return []
        key = self._filter_key()
        if not key:
            return []
        names = {q.name for q in self._queryables}
        found = (condition_from_dict(d) for d in settings.filters(key))
        return [c for c in found if c is not None and c.name in names]

    def _update_filter_button(self) -> None:
        active = self.active_filters()
        button = self.filter_button
        by_id = self.search_mode() != SEARCH_LOCATION
        button.setEnabled(bool(self._queryables) and not by_id)
        button.setChecked(bool(active) and not by_id)
        if by_id:
            text = self.tr("Filters do not apply to a search by id.")
        elif self._queryables is None:
            text = self.tr("Reading the filters of the collection…")
        elif not self._queryables:
            text = self.tr("This collection offers no filters besides cloud cover.")
        elif active:
            lines = [describe(c, self._queryables) for c in active]
            text = self.tr("Filters:") + "\n" + "\n".join(lines)
        else:
            text = self.tr("Filter the images by other properties")
        button.setToolTip(text)

    def _on_queryables_loaded(self, collection_id: str, found: list) -> None:
        if collection_id == self.search_panel.current_collection():
            self._queryables = found
            self._update_filter_button()

    def _show_filters(self) -> None:
        self._update_filter_button()  # a click toggles the pressed state
        if not self._queryables:
            return
        collection = self.session.collections.get(
            self.search_panel.current_collection()
        )
        dialog = FilterDialog(
            self._queryables,
            collection.display_name if collection else "",
            self.iface.mainWindow(),
        )
        dialog.set_conditions(self.active_filters())
        dialog.accepted.connect(lambda: self._apply_filters(dialog.conditions()))
        self._filter_dialog = dialog
        dialog.open()  # modal, like the settings

    def _apply_filters(self, conditions: list[Condition]) -> None:
        key = self._filter_key()
        if not key:
            return
        settings.set_filters(key, [condition_to_dict(c) for c in conditions])
        self._update_filter_button()
        if self.model.rowCount():
            self.search()

    def _connect(self) -> None:
        panel = self.search_panel
        panel.connectionChanged.connect(self._on_connection_changed)
        panel.collectionChanged.connect(self._on_collection_changed)
        panel.refreshRequested.connect(lambda: self.refresh_connections(reload=True))
        self.new_connection_action.triggered.connect(
            lambda: self.iface.openDataSourceManagerPage("stac")
        )
        self.settings_action.triggered.connect(self.settingsRequested)
        panel.searchRequested.connect(self.search)
        panel.cancelRequested.connect(self.session.cancel_search)

        self.session.catalog_loading.connect(self._on_catalog_loading)
        self.session.catalog_loaded.connect(self._on_catalog_loaded)
        self.session.catalog_failed.connect(self._on_catalog_failed)
        self.session.page_loaded.connect(self._on_page_loaded)
        self.session.queryables_loaded.connect(self._on_queryables_loaded)
        self.session.search_failed.connect(self._on_search_failed)
        self.session.search_canceled.connect(self._on_search_canceled)

        self.view.visibleRowsChanged.connect(self._request_thumbnails)
        self.view.viewRequested.connect(self.view_item)
        self.view.detailsRequested.connect(self.show_details)
        self.view.selectionModel().currentChanged.connect(self._on_current_changed)
        self.footprints_action.toggled.connect(self._toggle_footprints)
        self.more_button.clicked.connect(self._load_more)

        self.details.backRequested.connect(self.show_results)
        self.details.downloadRequested.connect(
            lambda item, entries: self.download_selection(
                item, entries, ask_folder=True
            )
        )
        self.details.addRequested.connect(self.add_selection)
        self.details.zoomRequested.connect(self.highlighter.zoom_to)
        self.details.copyUrlRequested.connect(
            lambda item: QApplication.clipboard().setText(item.self_href)
        )
        self.previews.loaded.connect(self._on_preview)

        self.downloads.finished.connect(self._on_download_finished)
        self.visibilityChanged.connect(self._on_visibility)

    # connections and catalog

    def _on_visibility(self, visible: bool) -> None:  # noqa: FBT001
        # No signal reports STAC connection changes; refresh when the dock shows.
        if visible:
            self.refresh_connections()

    def refresh_connections(self, *, reload: bool = False) -> None:
        """Reload the connection list; reload also reads the catalog again."""
        names = connections.connection_names()
        current = self.search_panel.current_connection() or (
            connections.selected_connection()
        )
        self.search_panel.set_connections(names, current)
        selected = self.search_panel.current_connection()
        loaded = self.session.connection.name if self.session.connection else ""
        info = connections.connection_info(selected)
        changed = (
            info is None
            or self.session.connection is None
            or info.url != self.session.connection.url
            # The catalog may have failed for lack of the new authentication.
            or (self.session.refresh_auth() and self.session.capabilities is None)
        )
        if selected != loaded or changed:
            self._on_connection_changed(selected, force=reload)
        elif reload and selected:
            self._clear_results()
            self.search_panel.set_collections([], "")
            self.session.reload()
        if not names:
            self.message(
                self.tr("No STAC connection in QGIS. Use + to create one."),
                Qgis.MessageLevel.Info,
            )

    def _on_connection_changed(self, name: str, *, force: bool = False) -> None:
        self._clear_results()
        self.search_panel.set_collections([], "")
        if not name:
            self.session.set_connection("")
            return
        connections.set_selected_connection(name)
        self.session.set_connection(name, force=force)

    def _on_catalog_loading(self) -> None:
        self.count_label.setText(self.tr("Reading catalog…"))
        self.search_panel.search_button.setEnabled(False)

    def _on_catalog_loaded(self, result) -> None:
        caps = result.capabilities
        self.search_panel.search_button.setEnabled(True)
        self._id_like = caps.id_like
        last = settings.last_search()["collections"]
        self.search_panel.set_collections(result.collections, last[0] if last else "")
        self._set_count(None)
        tooltip = self.tr(
            "STAC API: {api} · search GET: {get} · POST: {post} · CQL2: {cql2}"
        ).format(
            api=caps.is_api,
            get=caps.search_get,
            post=caps.search_post,
            cql2=caps.filter_cql2_text or caps.filter_cql2_json,
        )
        self.search_panel.connection_combo.setToolTip(tooltip)
        if not caps.can_search:
            self.message(
                self.tr(
                    "Static catalog: no server-side search. Items of the chosen "
                    "collection are listed and filtered locally."
                ),
                Qgis.MessageLevel.Warning,
            )

    def _on_catalog_failed(self, error: str) -> None:
        self.search_panel.search_button.setEnabled(True)
        self._set_count(None)
        self.message(error, Qgis.MessageLevel.Critical)

    def _on_collection_changed(self, collection_id: str) -> None:
        collection = self.session.collections.get(collection_id)
        has_eo = collection.has_eo if collection else None
        self.search_panel.set_cloud_enabled(has_eo is not False)
        self.sort_actions[SortOrder.LEAST_CLOUDY].setEnabled(has_eo is not False)
        self._update_sort_tooltip()
        self._queryables = None if collection_id else []
        self._update_filter_button()
        if collection_id:
            self.session.load_queryables(collection_id)

    # search

    def _warn_id_like(self) -> None:
        self.message(
            self.tr(
                "This catalog does not search by part of the id; type the exact id."
            ),
            Qgis.MessageLevel.Warning,
        )

    def search(self) -> None:
        if self.search_mode() == SEARCH_TEXT and not self._id_like:
            self._warn_id_like()
            return
        params, error = self.search_panel.params()
        if params is None:
            self.message(error, Qgis.MessageLevel.Warning)
            return
        settings.save_last_search(
            params.collections,
            self.search_panel.cloud_slider.value(),
            self.search_panel.aoi_mode(),
        )
        params.sort = self.sort_order()
        if self.search_mode() == SEARCH_LOCATION:
            params.filters = self.active_filters()
        plan = self.session.search(params)
        if plan is None:
            self.message(
                self.tr("This catalog cannot be searched."), Qgis.MessageLevel.Warning
            )
            return
        self._local_sort = plan.local_sort
        # A catalog may ignore the like filter: the plugin then checks the ids.
        self._check_id_like = bool(params.id_text) and plan.cloud_mode != (
            CloudFilterMode.CLIENT
        )
        self._update_sort_tooltip()
        self.search_panel.set_searching(True)
        self.count_label.setText(self.tr("Searching…"))
        if params.filters and plan.cloud_mode == CloudFilterMode.CLIENT:
            self.message(
                self.tr(
                    "The catalog does not filter on the server; the filters are "
                    "applied locally and pages may have fewer items."
                ),
                Qgis.MessageLevel.Info,
            )
        elif params.has_cloud_filter and plan.cloud_mode == CloudFilterMode.CLIENT:
            self.message(
                self.tr(
                    "The catalog does not filter by cloud cover; the filter is "
                    "applied locally and pages may have fewer items."
                ),
                Qgis.MessageLevel.Info,
            )

    def _load_more(self) -> None:
        if self.session.load_more():
            self.more_button.setEnabled(False)
            self.search_panel.set_searching(True)

    def _on_page_loaded(self, page: ItemPage, append: bool) -> None:  # noqa: FBT001
        if self._check_id_like and page.client_filtered:
            self._id_like_ignored()
            return
        self.search_panel.set_searching(False)
        self.more_button.setEnabled(True)
        if append and self._local_sort is not None:
            # The catalog does not sort: the loaded images are sorted here.
            items = self.model.items + page.items
            self.model.set_items(sort_items(items, self._local_sort))
        elif append:
            self.model.append_items(page.items)
        elif self._local_sort is not None:
            self.thumbnails.clear_queue()
            self.model.set_items(sort_items(page.items, self._local_sort))
            self.view.scrollToTop()
        else:
            self.thumbnails.clear_queue()
            self.model.set_items(page.items)
            self.view.scrollToTop()
        self._matched = page.number_matched
        self._set_count(page.number_matched)
        self.more_button.setVisible(self.session.has_more)
        if self.footprints_action.isChecked():
            self.footprints.set_items(page.items, append=append)

    def _id_like_ignored(self) -> None:
        self._check_id_like = False
        self.search_panel.set_searching(False)
        self._clear_results()
        self._id_like = False  # remembered until the catalog is read again
        self._warn_id_like()

    def _on_search_canceled(self) -> None:
        self.search_panel.set_searching(False)
        self.more_button.setEnabled(True)
        self.more_button.setVisible(self.session.has_more)
        self._set_count(self._matched)

    def _on_search_failed(self, error: str) -> None:
        self.search_panel.set_searching(False)
        self.more_button.setEnabled(True)
        self._set_count(self._matched)
        self.message(error, Qgis.MessageLevel.Critical)

    def _set_count(self, matched: int | None) -> None:
        shown = self.model.rowCount()
        if matched is not None:
            text = self.tr("{shown} of {total} images").format(
                shown=shown, total=matched
            )
        else:
            text = self.tr("{shown} images").format(shown=shown)
        self.count_label.setText(text)

    def _clear_results(self) -> None:
        self.session.cancel_search()
        self.thumbnails.cancel_all()
        self.thumbnails.clear_cache()
        self.model.clear()
        self.more_button.setVisible(False)
        self.highlighter.show(None)
        self.footprints.clear()
        self._matched = None
        self._set_count(None)
        self.show_results()

    def _auth(self) -> ConnectionAuth:
        return self.session.connection_auth() or ConnectionAuth()

    def _request_thumbnails(self, first: int, last: int) -> None:
        size = QSize(THUMB_SIZE, THUMB_SIZE)
        for row in range(last, first - 1, -1):
            item = self.model.item(row)
            thumb = item.thumbnail if item else None
            if thumb is not None:
                self.thumbnails.request(item.uid, thumb.href, self._auth(), size)

    def _toggle_footprints(self, checked: bool) -> None:  # noqa: FBT001
        if checked:
            self.footprints.set_items(self.model.items)
        else:
            self.footprints.remove()

    def _on_current_changed(self, current, _previous) -> None:
        self.highlighter.show(self.model.item(current.row()))

    # details

    def show_details(self, item: Item) -> None:
        collection = self.session.collections.get(item.collection)
        self.details.set_item(item, collection.display_name if collection else "")
        self.highlighter.show(item)
        self.stack.setCurrentIndex(PAGE_DETAILS)
        preview = item.preview
        if preview is None:
            return
        key = "preview:" + item.uid
        image = self.previews.cached(key) or self.thumbnails.cached(item.uid)
        if image is not None:
            self.details.set_preview(image)
        self.previews.request(
            key, preview.href, self._auth(), QSize(PREVIEW_PIXELS, PREVIEW_PIXELS)
        )

    def _on_preview(self, key: str, image) -> None:
        item = self.details.item
        if item is not None and key == "preview:" + item.uid:
            self.details.set_preview(image)

    def show_results(self) -> None:
        self.stack.setCurrentIndex(PAGE_SEARCH)

    # downloads

    def _download_dir(self, *, ask: bool = False) -> str:
        directory = settings.download_dir()
        if not ask and directory and Path(directory).is_dir():
            return directory
        directory = QFileDialog.getExistingDirectory(
            self, self.tr("Download folder"), directory or str(Path.home())
        )
        if directory:
            settings.set_download_dir(directory)
        return directory

    def download_selection(
        self,
        item: Item,
        entries: list,
        *,
        ask_folder: bool = False,
        to_cache: bool = False,
    ) -> list[str]:
        """Downloads files, and the bands of compositions and indices; each
        entry is then added to the map, not the bands of a product."""
        products = {e.key: e for e in entries if isinstance(e, Recipe)}
        bands = {key: product_assets(item, p) for key, p in products.items()}
        chosen = [e for e in entries if not isinstance(e, Recipe)]
        assets: list[Asset] = []
        for asset in (*chosen, *(a for found in bands.values() for a in found)):
            if asset.is_downloadable and asset not in assets:
                assets.append(asset)
        refused = [a for a in assets if self._refused(item, [a], warn=False)]
        if refused:
            names = ", ".join(a.key for a in refused)
            self._warn_denied(names, access.S3, download=True)
            assets = [a for a in assets if a not in refused]
            if not assets:
                return []
        if not assets:
            self.message(self.tr("Nothing to download."), Qgis.MessageLevel.Info)
            return []
        directory = (
            settings.cache_dir() if to_cache else self._download_dir(ask=ask_folder)
        )
        if not directory:
            return []
        targets = [(a, destination_path(directory, item, a)) for a in assets]
        paths = {a.key: str(p) for a, p in targets}
        existing = [p for _a, p in targets if p.exists()]
        if existing:
            answer = QMessageBox.question(
                self,
                self.tr("Overwrite files"),
                self.tr("{n} file(s) already exist. Overwrite them?").format(
                    n=len(existing)
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                targets = [(a, p) for a, p in targets if not p.exists()]
        keys = []
        for asset, path in targets:
            request = DownloadRequest(
                # GDAL signs s3:// copies with the AWS options.
                url=asset.href if asset.href.startswith("s3://") else asset.http_href(),
                destination=path,
                auth=self._auth(),
                expected_size=asset.size,
                checksum=asset.checksum,
                label=f"{item.id} {asset.key}",
            )
            if self.downloads.enqueue(request):
                keys.append(request.key)
                # Loadable files go to the map once downloaded.
                if asset in chosen and can_load(asset):
                    self._pending_load[request.key] = (item, asset)
        for key, product in products.items():
            if all(a.key in paths for a in bands[key]):
                self._add_when_downloaded(
                    lambda product=product: self.add_product(item, product),
                    {paths[a.key] for a in bands[key]},
                )
        if keys:
            self._show_downloads()
        return keys

    def _show_downloads(self) -> None:
        """One card while there are downloads; it cancels the queue too."""
        card = self._downloads_card
        if card is not None and card in self.notice.cards:
            self._update_downloads()
        elif self.downloads.active_count:
            self._downloads_card = self.notice.show_notice(
                self._downloads_text(),
                Qgis.MessageLevel.Info,
                choices=[(self.tr("Cancel all"), self.downloads.cancel_all)],
            )

    def _downloads_text(self) -> str:
        return self.tr("Downloads in progress or waiting: {n}").format(
            n=self.downloads.active_count
        )

    def _update_downloads(self) -> None:
        card = self._downloads_card
        if card is None or card not in self.notice.cards:
            return
        if self.downloads.active_count:
            card.text.setText(self._downloads_text())
        else:
            card.dismiss()

    def _prepare_download(
        self, request: DownloadRequest, start: Callable[[], None]
    ) -> None:
        """A download may wait in the queue longer than its URL is valid."""
        if not needs_refresh(request.url):
            start()
            return

        def on_done(task: SignTask) -> None:
            request.url = (task.result or {}).get(request.url, request.url)
            start()

        task = SignTask([request.url])
        task.done.connect(on_done)
        self.registry.start(task)

    def _add_when_downloaded(self, then: Callable[[], None], keys: set[str]) -> None:
        """Calls `then` once the downloads are in; now if none is running."""
        waiting = {key for key in keys if self.downloads.is_active(key)}
        if waiting:
            self._pending_products.append((then, waiting))
        else:
            then()

    def _advance_products(self, key: str, *, ok: bool) -> None:
        """Adds the products whose last band arrived; drops them on failure."""
        ready = []
        for pending in [p for p in self._pending_products if key in p[1]]:
            then, waiting = pending
            waiting.discard(key)
            if not ok or not waiting:
                self._pending_products.remove(pending)
            if ok and not waiting:
                ready.append(then)
        for then in ready:
            then()

    def _on_download_finished(self, result) -> None:
        if self._closed:
            return
        self._update_downloads()
        pending = self._pending_load.pop(result.request.key, None)
        if result.ok:  # the file on disk can enable the eye and Add to map
            self.view.refresh_actions()
            self.details.refresh_actions()
        self._advance_products(result.request.key, ok=result.ok)
        if not result.ok:
            if result.denied:
                self._warn_denied(result.request.label, result.denied, download=True)
            elif result.error:
                self.message(
                    self.tr("Download failed: {name}: {error}").format(
                        name=result.request.label, error=result.error
                    ),
                    Qgis.MessageLevel.Critical,
                )
            return
        if pending is not None:
            item, asset = pending
            self._add_asset(item, asset, str(result.request.destination))
        folder = result.request.destination.parent
        cache = settings.cache_dir()
        if cache and folder.is_relative_to(Path(cache)):
            return
        self.notice.show_notice(
            self.tr("Downloaded {name}").format(name=result.request.destination.name),
            Qgis.MessageLevel.Success,
            choices=[
                (
                    self.tr("Open folder"),
                    lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))),
                )
            ],
            seconds=MESSAGE_SECONDS,
        )

    # add to map

    def _renew_urls(self, assets: list[Asset], then: Callable[[], None]) -> bool:
        """True when signed URLs expired: `then` runs once they are renewed."""
        expired = [a for a in assets if needs_refresh(a.href)]
        if not expired or self._urls_renewed:
            return False

        def on_done(task: SignTask) -> None:
            if task.was_canceled:
                return
            if task.error or not task.result:
                self.message(task.error, Qgis.MessageLevel.Critical)
                return
            for asset in expired:
                asset.href = task.result.get(asset.href, asset.href)
            # Once only, or a wrong system clock would renew them forever.
            self._urls_renewed = True
            try:
                then()
            finally:
                self._urls_renewed = False

        task = SignTask([a.href for a in expired])
        task.done.connect(on_done)
        self.registry.start(task)
        return True

    def add_selection(self, item: Item, assets: list[Asset], products: list) -> None:
        skipped = [a.key for a in assets if not can_load(a)]
        for asset in assets:
            if can_load(asset):
                self.load_asset(item, asset)
        for product in products:
            self.add_product(item, product)
        if skipped:
            self.message(
                self.tr("Cannot be added to the map (download only): {keys}").format(
                    keys=", ".join(skipped)
                ),
                Qgis.MessageLevel.Info,
            )

    def load_asset(self, item: Item, asset: Asset) -> None:
        local = local_copy(item, asset)
        if local is not None:
            self._add_asset(item, asset, str(local))
            return
        # Rasters are checked by LayerTask from the file itself.
        if needs_local_copy(asset, self._auth()) or (
            not asset.is_raster and needs_download_to_load(asset)
        ):
            self._ask_download(
                item,
                [asset],
                self.tr(
                    "The file {key} is not optimized for remote access. Download it "
                    "for faster browsing. Access over the internet can take "
                    "several minutes for each interaction with the map."
                ).format(key=html.escape(asset.key)),
                self.tr("File not optimized for remote access"),
                lambda: self._add_asset(item, asset),
                size=asset.size or 0,
            )
            return
        self._add_asset(item, asset)

    def _add_asset(
        self,
        item: Item,
        asset: Asset,
        local_path: str | None = None,
        *,
        check_overviews: bool = True,
    ) -> None:
        if local_path is None and self._refused(item, [asset], asset.key):
            return
        if local_path is None and self._renew_urls(
            [asset],
            lambda: self._add_asset(item, asset, check_overviews=check_overviews),
        ):
            return
        task = LayerTask(
            f"{item.id} {asset.key}",
            asset,
            self._auth(),
            local_path,
            check_overviews=check_overviews and local_path is None,
        )
        task.done.connect(lambda t, item=item: self._on_layer_done(t, item))
        self.registry.start(task)

    def _on_layer_done(self, task: LayerTask, item: Item | None = None) -> None:
        if task.was_canceled:
            return
        if task.slow is not None and item is not None:
            self._ask_slow_raster(item, task.asset, task.slow)
            return
        if task.denied:
            self._warn_denied(task.asset.key, task.denied)
            return
        if task.layer is None:
            self.message(
                task.error
                or self.tr("Could not open {key}.").format(key=task.asset.key),
                Qgis.MessageLevel.Critical,
            )
            return
        add_layer(task.layer)

    def _ask_slow_raster(self, item: Item, asset: Asset, slow: SlowRaster) -> None:
        if slow.jp2:
            text = self.tr(
                "The image {key} is in JP2 (JPEG 2000) format, which is slow to "
                "read over the internet. QGIS may stop responding while it loads, "
                "for example when you zoom. Download it for faster browsing."
            )
        else:
            text = self.tr(
                "The image {key} is not optimized for remote access. Download it "
                "for faster browsing. Access over the internet can take several "
                "minutes for each interaction with the map."
            )
        self._ask_download(
            item,
            [asset],
            text.format(key=html.escape(asset.key)),
            self.tr("Image not optimized for remote access"),
            lambda: self._add_asset(item, asset, check_overviews=False),
            size=slow.size,
        )

    def _slow_bands_text(self, name: str, slow: dict[str, SlowRaster]) -> str:
        """Notice for the slow bands, by asset key, of a composition or index."""
        jp2 = [key for key, raster in slow.items() if raster.jp2]
        if not jp2:
            #: {name} is a composition or an index, {keys} a list of bands.
            text = self.tr(
                "Bands of {name} not optimized for remote access: {keys}. Download "
                "them for faster browsing. Access over the internet can take "
                "several minutes for each interaction with the map."
            )
        elif len(jp2) == len(slow):
            #: {name} is a composition or an index, {keys} a list of bands.
            text = self.tr(
                "Bands of {name} in JP2 (JPEG 2000) format, which is slow to read "
                "over the internet: {keys}. QGIS may stop responding while they "
                "load, for example when you zoom. Download them for faster browsing."
            )
        else:
            #: {name} is a composition or an index, {keys} a list of bands and
            #: {jp2} the ones of that list in JP2 format.
            text = self.tr(
                "Bands of {name} not optimized for remote access: {keys}. These are "
                "in JP2 (JPEG 2000) format, which is slow to read over the "
                "internet: {jp2}. QGIS may stop responding while they load, for "
                "example when you zoom. Download them all for faster browsing."
            )
        return text.format(
            name=html.escape(name),
            keys=html.escape(", ".join(slow)),
            jp2=html.escape(", ".join(jp2)),
        )

    def _ask_download(
        self,
        item: Item,
        assets: list[Asset],
        text: str,
        title: str,
        open_remotely: Callable[[], None],
        *,
        size: int = 0,
        then: Callable[[], None] | None = None,
    ) -> None:
        """The same notice for every file slow over the network: download it
        to the cache and then add it (or call `then` once all are in), or
        open it remotely, unless the settings do not let images do it.
        """
        message = f"<p>{text}</p>"
        if size:
            total = self.tr("Download size: {size}").format(
                size=QgsFileUtils.representFileSize(size)
            )
            message += f"<p>{total}</p>"

        def start_download() -> None:
            started = self.download_selection(item, assets, to_cache=True)
            if then is None:
                for key in started:
                    self._pending_load[key] = (item, assets[0])
                return
            for key in started:
                self._pending_load.pop(key, None)  # the bands are not added alone
            if started:
                self._pending_products.append((then, set(started)))

        choices = [(self.tr("Download"), start_download)]
        if not (settings.remote_cog_only() and all(a.is_raster for a in assets)):
            choices.append((self.tr("Open remotely"), open_remotely))
        # Stays until a choice; closing it cancels.
        self.notice.show_notice(
            message,
            Qgis.MessageLevel.Warning,
            title=title,
            choices=choices,
        )

    def _refused(
        self, item: Item, assets: list[Asset], name: str = "", *, warn: bool = True
    ) -> bool:
        """Applies the storage options of s3:// assets.

        True, with the credentials notice, when a requester pays bucket would
        refuse them because no AWS credentials are set.
        """
        keys = s3_keys(self._auth())
        refused = False
        for asset in assets:
            found = apply_storage(item, asset, keys)
            refused = needs_credentials(found, keys) or refused
        if refused and warn:
            self._warn_denied(name, access.S3)
        return refused

    def _warn_denied(self, name: str, kind: str, *, download: bool = False) -> None:
        """Explains a refused access and opens where the credentials go."""
        if kind == access.S3:
            where = (
                self.tr("Could not download {name}.")
                if download
                else self.tr("Could not open {name}.")
            ).format(name=name)
            text = (
                self.tr(
                    '{where} The S3 bucket refused the keys of the "AWS S3" '
                    'authentication of the STAC connection "{connection}". Check '
                    "the access key, secret key and region."
                )
                if is_s3_auth(self._auth().auth_cfg)
                else self.tr(
                    "{where} The image is in an S3 bucket that needs credentials. "
                    'Edit the STAC connection "{connection}" and choose an '
                    '"AWS S3" authentication with your access key, secret key '
                    "and region."
                )
            ).format(
                where=where,
                connection=self.session.connection.name
                if self.session.connection
                else "",
            )
        elif download:
            text = self.tr(
                "Could not download {name}: the provider refused access "
                "(HTTP 401 or 403). Check the authentication of the STAC "
                "connection."
            ).format(name=name)
        else:
            text = self.tr(
                "The provider refused access to {name} (HTTP 401 or 403). "
                "Check the authentication of the STAC connection."
            ).format(name=name)
        self.notice.show_notice(
            text,
            Qgis.MessageLevel.Warning,
            title=self.tr("Credentials required"),
            choices=[(self.tr("Edit connection"), self._edit_connection)],
        )

    def _edit_connection(self) -> None:
        """QGIS has no API for its edit dialog: opens the STAC page on it."""
        if self.session.connection is not None:
            connections.set_selected_connection(self.session.connection.name)
        self.iface.openDataSourceManagerPage("stac")

    def view_item(self, item: Item) -> None:
        """The card eye: a ready image, the color bands, or one band."""
        image, assets, reason = natural_color(item)
        if image is not None:
            self.load_asset(item, image)
        elif assets:
            natural = recipes.current(recipes.RGB, "natural_color")
            self._add_bands(item, natural, assets)
        else:
            self.message(reason, Qgis.MessageLevel.Warning)

    def add_product(self, item: Item, product: Recipe) -> None:
        assets = product_assets(item, product)
        if not assets:
            self.message(
                self.tr("{name}: bands not found in this image.").format(
                    name=product.name
                ),
                Qgis.MessageLevel.Warning,
            )
            return
        self._add_bands(item, product, assets)

    def _add_bands(
        self,
        item: Item,
        product: Recipe,
        assets: list[Asset],
        *,
        check_overviews: bool = True,
    ) -> None:
        """Builds the composition or index VRT of the bands, reading the ones
        already downloaded or cached from disk."""
        locals_ = [local_copy(item, a) for a in assets]
        remote = [a for a, local in zip(assets, locals_, strict=True) if local is None]
        if self._refused(item, remote, product.name):
            return
        if self._renew_urls(
            remote,
            lambda: self._add_bands(
                item, product, assets, check_overviews=check_overviews
            ),
        ):
            return
        for asset in remote:
            if asset.href.startswith(("http://", "https://")):
                register_gdal_credentials(asset.href, self._auth())
        paths = [
            str(local) if local is not None else gdal_path(a.href)
            for a, local in zip(assets, locals_, strict=True)
        ]
        name = f"{item.id} {product.name}"
        output = self.vrt_dir / f"{safe_name(item.uid)}_{product.key}.vrt"
        scale_offsets = [
            (a.bands[0].scale, a.bands[0].offset) if a.bands else (None, None)
            for a in assets
        ]
        task = VrtTask(
            name,
            paths,
            str(output),
            product,
            scale_offsets=scale_offsets,
            check_overviews=check_overviews,
        )
        # Stays until the layer is on the map or fails; Cancel if it is slow.
        card = self.notice.show_notice(
            self.tr("Preparing {name}…").format(name=product.name),
            Qgis.MessageLevel.Info,
        )
        timer = QTimer(card)  # dies with the card
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: card.add_choice(self.tr("Cancel"), task.cancel))
        timer.start(CANCEL_AFTER_MS)
        task.done.connect(lambda t: self._on_vrt_done(t, item, product, assets, card))
        self.registry.start(task)

    def _on_vrt_done(
        self,
        task: VrtTask,
        item: Item | None = None,
        product: Recipe | None = None,
        assets: list[Asset] | None = None,
        card=None,
    ) -> None:
        if self._closed:  # the widgets may be gone
            return
        if card is not None and card in self.notice.cards:
            card.dismiss()
        if task.was_canceled:
            return
        if task.slow and item is not None and product is not None and assets:
            slow_assets = [assets[i] for i, _slow in task.slow]
            sizes = [s.size for _i, s in task.slow]
            slow = {assets[i].key: raster for i, raster in task.slow}
            self._ask_download(
                item,
                slow_assets,
                self._slow_bands_text(product.name, slow),
                self.tr("Image not optimized for remote access"),
                lambda: self._add_bands(item, product, assets, check_overviews=False),
                size=sum(sizes) if all(sizes) else 0,
                then=lambda: self._add_bands(item, product, assets),
            )
            return
        if task.denied:
            self._warn_denied(task.name, task.denied)
            return
        if task.error or not task.result:
            self.message(task.error, Qgis.MessageLevel.Critical)
            return
        if task.layer is None:
            self.message(
                self.tr("Could not open {name}.").format(name=task.name),
                Qgis.MessageLevel.Critical,
            )
            return
        add_layer(task.layer)

    # helpers

    def message(self, text: str, level: Qgis.MessageLevel) -> None:
        if text:
            self.notice.show_notice(text, level, seconds=MESSAGE_SECONDS)

    def apply_settings(self) -> None:
        self.footprints.set_color(settings.footprint_color())
        self.highlighter.set_color(settings.selected_color())
        self.downloads.set_max_concurrent(settings.max_concurrent_downloads())
        self.details.refresh_products()
        self.view.refresh_actions()

    def shutdown(self) -> None:
        self._closed = True
        self.session.shutdown()
        self.registry.cancel_all()
        self.downloads.cancel_all()
        self.thumbnails.close()
        self.previews.close()
        self.highlighter.remove()
