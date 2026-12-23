# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Connection, catalog and search state shared by the dock widgets."""

from typing import TYPE_CHECKING

from qgis.PyQt.QtCore import QCoreApplication, QObject, pyqtSignal

from emi_stac.core.connections import ConnectionInfo, connection_info
from emi_stac.core.queryables import Queryable, queryables_url
from emi_stac.core.search_service import (
    SearchPlan,
    SearchRequest,
    build_search,
    build_static_browse,
    next_request,
)
from emi_stac.core.url_signing import UrlSigner, signer_for
from emi_stac.models.search_params import SearchParams
from emi_stac.tasks.base_task import TaskRegistry
from emi_stac.tasks.capabilities_task import CatalogResult, CatalogTask
from emi_stac.tasks.queryables_task import QueryablesTask
from emi_stac.tasks.search_task import SearchTask

if TYPE_CHECKING:
    from emi_stac.models.catalog import Capabilities, ItemPage
    from emi_stac.models.collection import Collection


class StacSession(QObject):
    catalog_loading = pyqtSignal()
    catalog_loaded = pyqtSignal(object)
    catalog_failed = pyqtSignal(str)
    search_started = pyqtSignal(object)
    page_loaded = pyqtSignal(object, bool)
    search_failed = pyqtSignal(str)
    search_canceled = pyqtSignal()
    # collection id, list of Queryable (empty when there are none)
    queryables_loaded = pyqtSignal(str, object)

    def __init__(self, registry: TaskRegistry, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.registry = registry
        self.connection: ConnectionInfo | None = None
        self.capabilities: Capabilities | None = None
        self.collections: dict[str, Collection] = {}
        self.signer: UrlSigner | None = None
        self.sign_urls = True
        self._catalog_generation = 0
        self._search_generation = 0
        self._catalog_task: CatalogTask | None = None
        self._search_task: SearchTask | None = None
        self._plan: SearchPlan | None = None
        self._last_request: SearchRequest | None = None
        self._next_link = None
        # catalogs already read in this QGIS session, by (name, url)
        self._catalog_cache: dict[tuple[str, str], CatalogResult] = {}
        # queryables by (catalog url, collection id)
        self._queryables: dict[tuple[str, str], list[Queryable]] = {}

    @property
    def has_more(self) -> bool:
        return self._next_link is not None

    def refresh_auth(self) -> bool:
        """Read the connection authentication again; True when it changed."""
        if self.connection is None:
            return False
        info = connection_info(self.connection.name)
        if (
            info is None
            or info.url != self.connection.url
            or info.auth == self.connection.auth
        ):
            return False
        self.connection = info
        return True

    def connection_auth(self):
        self.refresh_auth()
        return self.connection.auth if self.connection else None

    def set_connection(self, name: str, *, force: bool = False) -> bool:
        """Read the connection from QGIS and load capabilities and collections.

        A catalog read before is reused unless force is set.
        """
        self.cancel_search()
        if self._catalog_task is not None:
            self._catalog_task.cancel()
            self._catalog_task = None
        self._catalog_generation += 1
        self.connection = connection_info(name)
        self.capabilities = None
        self.collections = {}
        self._next_link = None
        if self.connection is None:
            return False
        self.signer = signer_for(self.connection.url)
        if force:
            url = self.connection.url
            self._queryables = {
                k: found for k, found in self._queryables.items() if k[0] != url
            }
        key = (self.connection.name, self.connection.url)
        cached = None if force else self._catalog_cache.get(key)
        if cached is not None:
            self._set_catalog(cached)
            return True
        task = CatalogTask(self.connection, self._catalog_generation)
        task.done.connect(self._on_catalog_done)
        self._catalog_task = task
        self.catalog_loading.emit()
        self.registry.start(task)
        return True

    def reload(self) -> bool:
        if self.connection is None:
            return False
        return self.set_connection(self.connection.name, force=True)

    def _on_catalog_done(self, task: CatalogTask) -> None:
        if task.generation != self._catalog_generation:
            return
        self._catalog_task = None
        if task.was_canceled:
            return
        if task.error or task.result is None:
            self.catalog_failed.emit(
                task.error
                or QCoreApplication.translate("EmiSTAC", "Could not read the catalog.")
            )
            return
        result: CatalogResult = task.result
        connection = task.connection
        self._catalog_cache[(connection.name, connection.url)] = result
        self._set_catalog(result)

    def _set_catalog(self, result: CatalogResult) -> None:
        self.capabilities = result.capabilities
        self.collections = {c.id: c for c in result.collections}
        self.catalog_loaded.emit(result)

    def _item_assets(self, collection_ids: list[str]) -> dict:
        ids = collection_ids or list(self.collections)
        return {
            cid: self.collections[cid].item_assets
            for cid in ids
            if cid in self.collections and self.collections[cid].item_assets
        }

    def queryables(self, collection_id: str) -> list[Queryable] | None:
        """Cached queryables; None while unknown."""
        if self.connection is None:
            return None
        return self._queryables.get((self.connection.url, collection_id))

    def load_queryables(self, collection_id: str) -> None:
        """Emits queryables_loaded, at once when they are known."""
        cached = self.queryables(collection_id)
        if cached is not None:
            self.queryables_loaded.emit(collection_id, cached)
            return
        caps = self.capabilities
        collection = self.collections.get(collection_id)
        url = queryables_url(collection) if collection else ""
        if self.connection is None or caps is None or not caps.is_api or not url:
            self.queryables_loaded.emit(collection_id, [])
            return
        task = QueryablesTask(collection_id, url, self.connection.auth)
        key = (self.connection.url, collection_id)
        task.done.connect(lambda t, key=key: self._on_queryables_done(t, key))
        self.registry.start(task)

    def _on_queryables_done(self, task: QueryablesTask, key: tuple[str, str]) -> None:
        if task.was_canceled:
            return
        found = task.result or []
        if not task.error:
            self._queryables[key] = found
        if self.connection is not None and self.connection.url == key[0]:
            self.queryables_loaded.emit(task.collection_id, found)

    def plan_search(self, params: SearchParams) -> SearchPlan | None:
        caps = self.capabilities
        if caps is None:
            return None
        if caps.can_search:
            return build_search(params, caps)
        if len(params.collections) == 1 and params.collections[0] in self.collections:
            collection = self.collections[params.collections[0]]
            if collection.url:
                return build_static_browse(params, collection.url)
        return None

    def search(self, params: SearchParams) -> SearchPlan | None:
        plan = self.plan_search(params)
        if plan is None or self.connection is None:
            return None
        self.cancel_search()
        self._plan = plan
        self._next_link = None
        self._start(plan.request, append=False, params=params)
        return plan

    def load_more(self) -> bool:
        if self._next_link is None or self._plan is None or self._last_request is None:
            return False
        request = next_request(self._next_link, self._last_request)
        self._start(request, append=True)
        return True

    def _start(
        self,
        request: SearchRequest,
        *,
        append: bool,
        params: SearchParams | None = None,
    ) -> None:
        self._search_generation += 1
        self.refresh_auth()
        collections = params.collections if params else []
        task = SearchTask(
            self.connection,
            request,
            self._plan.client_filter,
            self._item_assets(collections),
            self.signer if self.sign_urls else None,
            self._search_generation,
        )
        task.append = append
        task.done.connect(self._on_search_done)
        self._search_task = task
        self._last_request = request
        self.search_started.emit(self._plan)
        self.registry.start(task)

    def cancel_search(self) -> None:
        task, self._search_task = self._search_task, None
        if task is not None:
            self._search_generation += 1
            task.cancel()
            self.search_canceled.emit()

    def _on_search_done(self, task: SearchTask) -> None:
        # Results of an older search are discarded.
        if task.generation != self._search_generation:
            return
        self._search_task = None
        if task.was_canceled:
            self.search_canceled.emit()
            return
        if task.error or task.result is None:
            self.search_failed.emit(
                task.error or QCoreApplication.translate("EmiSTAC", "Search failed.")
            )
            return
        page: ItemPage = task.result
        self._next_link = page.next_link
        self.page_loaded.emit(page, task.append)

    def shutdown(self) -> None:
        self.cancel_search()
        if self._catalog_task is not None:
            self._catalog_task.cancel()
            self._catalog_task = None
