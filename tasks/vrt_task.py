# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.core import QgsRasterLayer
from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.core.composites import build_index_vrt
from emi_stac.core.layers import stretch_rgb, style_index
from emi_stac.core.rgb_composer import build_vrt
from emi_stac.tasks.base_task import BaseTask


class VrtTask(BaseTask):
    """Writes a composition or index VRT and prepares its layer.

    Opening the layer and computing its stretch read the remote bands, so
    both run here instead of blocking the QGIS interface.
    """

    def __init__(
        self,
        name: str,
        paths: list[str],
        output: str,
        *,
        index: bool = False,
        scale_offsets: list[tuple[float | None, float | None]] | None = None,
    ) -> None:
        super().__init__(
            QCoreApplication.translate("emiSTAC", "emiSTAC: preparing {name}").format(
                name=name
            )
        )
        self.name = name
        self.paths = paths
        self.output = output
        self.index = index
        self.scale_offsets = scale_offsets
        self.layer: QgsRasterLayer | None = None

    def execute(self) -> str:
        if self.index:
            path = build_index_vrt(self.paths, self.output, self.scale_offsets)
        else:
            path = build_vrt(self.paths, self.output)
        layer = QgsRasterLayer(path, self.name, "gdal")
        if layer.isValid():
            if self.index:
                style_index(layer)
            else:
                stretch_rgb(layer)
            layer.moveToThread(QCoreApplication.instance().thread())
            self.layer = layer
        return path
