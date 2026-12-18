# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.core import QgsRasterLayer
from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.core.composites import build_index_vrt
from emi_stac.core.layers import reopen, stretch_rgb, style_index
from emi_stac.core.recipes import Recipe, color_ramp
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
        recipe: Recipe,
        *,
        scale_offsets: list[tuple[float | None, float | None]] | None = None,
    ) -> None:
        super().__init__(
            QCoreApplication.translate("EmiSTAC", "EmiSTAC: preparing {name}").format(
                name=name
            )
        )
        self.name = name
        self.paths = paths
        self.output = output
        self.recipe = recipe
        self.scale_offsets = scale_offsets
        self.layer: QgsRasterLayer | None = None

    def execute(self) -> str:
        recipe = self.recipe
        if recipe.is_index:
            path = build_index_vrt(
                self.paths,
                self.output,
                self.scale_offsets,
                recipe.formula,
                list(recipe.band_names),
                feedback=self.feedback,
            )
        else:
            path = build_vrt(self.paths, self.output)
        layer = QgsRasterLayer(path, self.name, "gdal")
        if layer.isValid():
            if recipe.is_index:
                style_index(
                    layer, recipe.minimum, recipe.maximum, color_ramp(recipe.ramp)
                )
            else:
                stretch_rgb(layer)
            layer.moveToThread(QCoreApplication.instance().thread())
            self.layer = layer
        return path

    def finished(self, result: bool) -> None:  # noqa: FBT001
        # The stretch computed above is kept; the layer is reopened here.
        if self.layer is not None:
            self.layer = reopen(self.layer)
        super().finished(result)
