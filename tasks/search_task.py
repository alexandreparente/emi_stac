# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.core.connections import ConnectionInfo
from emi_stac.core.search_service import ClientFilter, SearchRequest, run_search
from emi_stac.core.url_signing import UrlSigner
from emi_stac.models.catalog import ItemPage
from emi_stac.tasks.base_task import BaseTask


class SearchTask(BaseTask):
    def __init__(
        self,
        connection: ConnectionInfo,
        request: SearchRequest,
        client_filter: ClientFilter,
        item_assets: dict | None = None,
        signer: UrlSigner | None = None,
        generation: int = 0,
    ) -> None:
        super().__init__(
            QCoreApplication.translate("emiSTAC", "emiSTAC: searching items"),
            generation,
        )
        self.connection = connection
        self.request = request
        self.client_filter = client_filter
        self.item_assets = item_assets or {}
        self.signer = signer

    def execute(self) -> ItemPage:
        page = run_search(
            self.request,
            self.connection.auth,
            self.client_filter,
            self.item_assets,
            self.feedback,
        )
        if self.signer is not None:
            self.signer.sign_items(page.items, self.feedback)
        return page
