# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import pytest
from qgis.PyQt.QtCore import QRect, Qt
from qgis.PyQt.QtGui import QFontMetrics, QImage, QPainter
from qgis.PyQt.QtWidgets import QStyleOptionViewItem

from emi_stac.core.thumbnail_loader import ThumbnailLoader
from emi_stac.models.item import Item
from emi_stac.ui.result_delegate import ROW_HEIGHT, ResultDelegate
from emi_stac.ui.results_model import ResultsModel

ITEM_ID = "S2B_MSIL2A_20261201T131239_R138_T23KLP_20261201T165012"


class RecordingPainter(QPainter):
    def __init__(self, device) -> None:
        super().__init__(device)
        self.texts = []

    def drawText(self, rect, flags, text):
        self.texts.append(text)
        return super().drawText(rect, flags, text)


@pytest.fixture
def model():
    model = ResultsModel(ThumbnailLoader())
    properties = {"s2:mgrs_tile": "23KLP", "platform": "sentinel-2b"}
    model.set_items(
        [Item(id=ITEM_ID, collection="sentinel-2-l2a", properties=properties)]
    )
    return model


def _texts(model, width):
    image = QImage(width, ROW_HEIGHT, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    option = QStyleOptionViewItem()
    option.rect = QRect(0, 0, width, ROW_HEIGHT)
    option.fontMetrics = QFontMetrics(option.font)
    painter = RecordingPainter(image)
    ResultDelegate().paint(painter, option, model.index(0))
    painter.end()
    return painter.texts


def test_card_shows_the_id_and_not_the_tile(model):
    assert _texts(model, 2000) == [ITEM_ID, "—", "Sentinel-2B", "—"]


def test_long_id_is_elided_to_the_card_width(model):
    narrow, wide = _texts(model, 380)[0], _texts(model, 480)[0]
    assert len(narrow) < len(wide) < len(ITEM_ID)
    for text in (narrow, wide):
        assert text.endswith("…")
        assert ITEM_ID.startswith(text[:-1])


def test_tooltip_is_the_full_id(model):
    assert model.index(0).data(Qt.ItemDataRole.ToolTipRole) == ITEM_ID
