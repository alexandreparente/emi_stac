# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.core.queryables import Queryable, fetch_queryables
from emi_stac.tasks.base_task import BaseTask
from emi_stac.utils.authentication import ConnectionAuth


class QueryablesTask(BaseTask):
    """Reads the fields a collection can be filtered on."""

    def __init__(self, collection_id: str, url: str, auth: ConnectionAuth) -> None:
        super().__init__(
            QCoreApplication.translate(
                "EmiSTAC", "EmiSTAC: reading the filters of {name}"
            ).format(name=collection_id)
        )
        self.collection_id = collection_id
        self.url = url
        self.auth = auth

    def execute(self) -> list[Queryable]:
        return fetch_queryables(self.url, self.auth, self.feedback)
