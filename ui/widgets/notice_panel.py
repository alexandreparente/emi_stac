# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from collections.abc import Callable

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

ICON_SIZE = 16
# Same tones as the QGIS message bar for information.
STYLE = (
    "QFrame#notice { background: #e7f5fe; border: 1px solid #bee5fb;"
    " border-radius: 4px; } QFrame#notice QLabel { color: #1f2d3a; }"
)


class NoticePanel(QFrame):
    """Message with choices at the bottom of the dock; the text wraps, so
    the panel grows with it. Closing it is the same as cancelling."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("notice")
        self.setStyleSheet(STYLE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.setSpacing(6)

        header = QHBoxLayout()
        icon = QLabel(self)
        icon.setPixmap(
            QgsApplication.getThemeIcon("/mIconInfo.svg").pixmap(
                QSize(ICON_SIZE, ICON_SIZE)
            )
        )
        header.addWidget(icon)
        self.title = QLabel(self)
        font = self.title.font()
        font.setBold(True)
        self.title.setFont(font)
        header.addWidget(self.title, 1)
        self.close_button = QToolButton(self)
        self.close_button.setIcon(QgsApplication.getThemeIcon("/mIconClose.svg"))
        self.close_button.setAutoRaise(True)
        self.close_button.clicked.connect(self.hide)
        header.addWidget(self.close_button)
        layout.addLayout(header)

        self.text = QLabel(self)
        self.text.setWordWrap(True)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.text)

        self.buttons = QHBoxLayout()
        self.buttons.addStretch(1)
        layout.addLayout(self.buttons)
        self.hide()

    def show_notice(
        self, title: str, text: str, choices: list[tuple[str, Callable[[], None]]]
    ) -> None:
        """Replaces any notice shown; each choice hides the panel first."""
        while self.buttons.count() > 1:
            widget = self.buttons.takeAt(1).widget()
            if widget is not None:
                widget.deleteLater()
        self.title.setText(title)
        self.text.setText(text)
        for label, action in choices:
            button = QPushButton(label, self)
            button.clicked.connect(lambda _checked=False, a=action: self._choose(a))
            self.buttons.addWidget(button)
        self.show()

    def _choose(self, action: Callable[[], None]) -> None:
        self.hide()
        action()
