# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.core.capabilities import detect_capabilities
from emi_stac.core.collection_service import fetch_collections
from emi_stac.core.connections import ConnectionInfo
from emi_stac.models.catalog import Capabilities
from emi_stac.models.collection import Collection
from emi_stac.tasks.base_task import BaseTask


class CatalogResult:
    def __init__(self, capabilities: Capabilities, collections: list[Collection]):
        self.capabilities = capabilities
        self.collections = collections


class CatalogTask(BaseTask):
    """Capabilities detection followed by the collection list."""

    def __init__(self, connection: ConnectionInfo, generation: int = 0) -> None:
        super().__init__(
            QCoreApplication.translate(
                "emiSTAC", "EmiSTAC: reading catalog {name}"
            ).format(name=connection.name),
            generation,
        )
        self.connection = connection

    def execute(self) -> CatalogResult:
        caps = detect_capabilities(
            self.connection.url, self.connection.auth, self.feedback
        )
        self.setProgress(30)
        collections = fetch_collections(caps, self.connection.auth, self.feedback)
        return CatalogResult(caps, collections)
