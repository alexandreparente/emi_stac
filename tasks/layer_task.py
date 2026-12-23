# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.core import QgsMapLayer  # noqa: TC002
from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.core.access import AccessDeniedError, open_dataset
from emi_stac.core.layers import (
    SlowRaster,
    band_limits,
    create_layer,
    hide_black_borders,
    is_remote,
    layer_source,
    slow_remote_raster,
)
from emi_stac.models.asset import Asset
from emi_stac.tasks.base_task import BaseTask
from emi_stac.utils import settings
from emi_stac.utils.authentication import ConnectionAuth, register_gdal_credentials
from emi_stac.utils.network import raise_if_canceled


class LayerTask(BaseTask):
    """Reads the remote headers away from the interface, then opens the layer."""

    def __init__(
        self,
        name: str,
        asset: Asset,
        auth: ConnectionAuth,
        local_path: str | None = None,
        *,
        check_overviews: bool = False,
    ) -> None:
        super().__init__(
            QCoreApplication.translate("EmiSTAC", "EmiSTAC: opening {name}").format(
                name=name
            )
        )
        self.name = name
        self.asset = asset
        self.auth = auth
        self.local_path = local_path
        self.layer: QgsMapLayer | None = None
        self.limits: list[tuple[float, float]] | None = None
        self.check_overviews = check_overviews
        # Set when the remote raster is slow to show; the layer is then left
        # to the user's choice.
        self.slow: SlowRaster | None = None
        # access.S3 or access.HTTP when the provider asks for credentials.
        self.denied = ""

    def execute(self) -> None:
        # GDAL only here; the layer is created in finished(), main thread.
        source = layer_source(self.asset, self.local_path)
        if source is not None and source.provider == "gdal":
            if self.local_path is None and is_remote(self.asset.href):
                if self.asset.href.startswith(("http://", "https://")):
                    register_gdal_credentials(self.asset.href, self.auth)
                if self._denied(source.uri):
                    return
                raise_if_canceled(self.feedback)
                if self.check_overviews:
                    self.slow = slow_remote_raster(source.uri)
                    if self.slow is not None:
                        return
            raise_if_canceled(self.feedback)
            # Reads the headers too, so the layer then opens quickly.
            self.limits = band_limits(source.uri)

    def _denied(self, path: str) -> bool:
        try:
            open_dataset(path)
        except AccessDeniedError as exc:
            self.denied = exc.kind
        except RuntimeError:
            pass  # create_layer reports it
        return bool(self.denied)

    def on_finished(self, result: bool) -> None:  # noqa: FBT001
        if result and self.slow is None and not self.denied:
            self.layer = create_layer(
                self.asset, self.name, self.auth, self.local_path, self.limits
            )
            if self.layer is not None and settings.transparent_borders():
                hide_black_borders(self.layer)
