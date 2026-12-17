# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.core import QgsMapLayer
from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.core.layers import create_layer
from emi_stac.models.asset import Asset
from emi_stac.tasks.base_task import BaseTask
from emi_stac.utils.authentication import ConnectionAuth


class LayerTask(BaseTask):
    """Opens an asset layer away from the interface; remote headers can be slow."""

    def __init__(
        self,
        name: str,
        asset: Asset,
        auth: ConnectionAuth,
        local_path: str | None = None,
    ) -> None:
        super().__init__(
            QCoreApplication.translate("emiSTAC", "emiSTAC: opening {name}").format(
                name=name
            )
        )
        self.name = name
        self.asset = asset
        self.auth = auth
        self.local_path = local_path
        self.layer: QgsMapLayer | None = None

    def execute(self) -> QgsMapLayer | None:
        layer = create_layer(self.asset, self.name, self.auth, self.local_path)
        if layer is not None:
            layer.moveToThread(QCoreApplication.instance().thread())
        self.layer = layer
        return layer
