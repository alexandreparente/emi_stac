# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.core.url_signing import refresh_href
from emi_stac.tasks.base_task import BaseTask


class SignTask(BaseTask):
    """Signs again the hrefs whose signature expired; the result maps old to new."""

    def __init__(self, hrefs: list[str]) -> None:
        super().__init__(
            QCoreApplication.translate("EmiSTAC", "EmiSTAC: renewing the access")
        )
        self.hrefs = hrefs

    def execute(self) -> dict[str, str]:
        return {href: refresh_href(href, self.feedback) for href in self.hrefs}
