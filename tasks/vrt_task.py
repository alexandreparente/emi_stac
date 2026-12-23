# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.core import QgsRasterLayer  # noqa: TC002
from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.core.access import AccessDeniedError
from emi_stac.core.composites import build_index_vrt
from emi_stac.core.layers import (
    SlowRaster,
    hide_black_borders,
    open_styled_raster,
    rgb_limits,
    slow_remote_raster,
    stretch_rgb,
    style_index,
)
from emi_stac.core.recipes import Recipe, color_ramp
from emi_stac.core.rgb_composer import build_vrt
from emi_stac.tasks.base_task import BaseTask
from emi_stac.utils import settings
from emi_stac.utils.network import raise_if_canceled


class VrtTask(BaseTask):
    """Writes a composition or index VRT and prepares its layer.

    The bands and the stretch are read here with GDAL; the layer is created
    in the main thread.
    """

    def __init__(
        self,
        name: str,
        paths: list[str],
        output: str,
        recipe: Recipe,
        *,
        scale_offsets: list[tuple[float | None, float | None]] | None = None,
        check_overviews: bool = False,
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
        self.limits: list[tuple[float, float]] = []
        self.check_overviews = check_overviews
        # Index in `paths` and reasons of each remote band that is slow to
        # show; the VRT is then left to the user's choice.
        self.slow: list[tuple[int, SlowRaster]] = []
        # access.S3 or access.HTTP when the provider asks for credentials.
        self.denied = ""

    def execute(self) -> str:
        if self.check_overviews:
            self.slow = self._slow_bands()
            if self.slow:
                return ""
        try:
            return self._build()
        except AccessDeniedError as exc:
            self.denied = exc.kind
            raise

    def _slow_bands(self) -> list[tuple[int, SlowRaster]]:
        slow = []
        for index, path in enumerate(self.paths):
            raise_if_canceled(self.feedback)
            if path.startswith(("/vsicurl/", "/vsis3/")):
                self.feedback.setProgress(100 * index / len(self.paths))
                found = slow_remote_raster(path)
                if found is not None:
                    slow.append((index, found))
        return slow

    def _build(self) -> str:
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
            path = build_vrt(self.paths, self.output, self.feedback)
        raise_if_canceled(self.feedback)
        # GDAL only here; QGIS objects are created in finished().
        if not recipe.is_index:
            self.limits = rgb_limits(path)
        return path

    def on_finished(self, result: bool) -> None:  # noqa: FBT001
        if result and self.result:
            layer = open_styled_raster(self.result, self.name)
            if layer.isValid():
                recipe = self.recipe
                if recipe.is_index:
                    style_index(
                        layer, recipe.minimum, recipe.maximum, color_ramp(recipe.ramp)
                    )
                else:
                    stretch_rgb(layer, self.limits)
                    if settings.transparent_borders():
                        hide_black_borders(layer)
                self.layer = layer
