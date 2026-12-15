# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-2.0-or-later

import json
from pathlib import Path

import pytest
from qgis.core import QgsApplication

FIXTURES = Path(__file__).parent / "fixtures"
_APP = None


@pytest.fixture(scope="session", autouse=True)
def qgis_app():
    global _APP  # noqa: PLW0603
    if QgsApplication.instance() is None:
        _APP = QgsApplication([], False)
        _APP.initQgis()
    return QgsApplication.instance()


@pytest.fixture
def load_fixture():
    def _load(name: str) -> dict:
        return json.loads((FIXTURES / name).read_text(encoding="utf-8"))

    return _load
