# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-2.0-or-later

from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.core.composites import build_index_vrt
from emi_stac.core.rgb_composer import build_vrt
from emi_stac.tasks.base_task import BaseTask


class VrtTask(BaseTask):
    """Reads the remote band headers and writes a composition or index VRT."""

    def __init__(
        self, name: str, paths: list[str], output: str, *, index: bool = False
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

    def execute(self) -> str:
        if self.index:
            return build_index_vrt(self.paths, self.output)
        return build_vrt(self.paths, self.output)
