# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtWidgets import QHBoxLayout, QLabel, QSlider, QWidget

MAX_CLOUD = 100


class CloudCoverSlider(QWidget):
    valueChanged = pyqtSignal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.slider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setRange(0, MAX_CLOUD)
        self.slider.setSingleStep(1)
        self.slider.setPageStep(10)
        self.slider.setValue(MAX_CLOUD)
        self.label = QLabel(self)
        self.label.setMinimumWidth(self.label.fontMetrics().horizontalAdvance("100 %"))
        self.label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.slider)
        layout.addWidget(self.label)
        self.slider.valueChanged.connect(self._on_changed)
        self._on_changed(self.slider.value())

    def _on_changed(self, value: int) -> None:
        self.label.setText(f"{value} %")
        self.valueChanged.emit(value)

    def value(self) -> int:
        return self.slider.value()

    def setValue(self, value: int) -> None:
        self.slider.setValue(max(0, min(MAX_CLOUD, int(value))))

    def max_cloud(self) -> int | None:
        """None when no limit is set (100 %)."""
        value = self.value()
        return None if value >= MAX_CLOUD else value
