# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Messages at the bottom of the dock, one card each, newest last.

The text wraps, so a card grows with it. A card with choices stays until
one is clicked; closing it is the same as cancelling.
"""

from collections.abc import Callable

from qgis.core import Qgis, QgsApplication
from qgis.PyQt.QtCore import QSize, Qt, QTimer, pyqtSignal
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
MAX_CARDS = 4
# Same tones as the QGIS message bar: background, border, icon.
LEVELS = {
    Qgis.MessageLevel.Info: ("#e7f5fe", "#bee5fb", "/mIconInfo.svg"),
    Qgis.MessageLevel.Success: ("#dff0d8", "#b2dba1", "/mIconSuccess.svg"),
    Qgis.MessageLevel.Warning: ("#fcf8e3", "#f5e0a3", "/mIconWarning.svg"),
    Qgis.MessageLevel.Critical: ("#f2dede", "#e4b9b9", "/mIconCritical.svg"),
}


class NoticeCard(QFrame):
    closed = pyqtSignal(object)

    def __init__(
        self,
        title: str,
        text: str,
        level: Qgis.MessageLevel,
        choices: list[tuple[str, Callable[[], None]]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.has_choices = bool(choices)
        background, border, icon_name = LEVELS.get(
            level, LEVELS[Qgis.MessageLevel.Info]
        )
        self.setObjectName("notice")
        self.setStyleSheet(
            f"QFrame#notice {{ background: {background}; border: 1px solid "
            f"{border}; border-radius: 4px; }} "
            "QFrame#notice QLabel { color: #1f2d3a; }"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 4, 6)
        layout.setSpacing(6)
        icon = QLabel(self)
        icon.setPixmap(
            QgsApplication.getThemeIcon(icon_name).pixmap(QSize(ICON_SIZE, ICON_SIZE))
        )
        layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)

        body = QVBoxLayout()
        body.setSpacing(4)
        self.title = QLabel(title, self)
        font = self.title.font()
        font.setBold(True)
        self.title.setFont(font)
        self.title.setVisible(bool(title))
        body.addWidget(self.title)
        self.text = QLabel(text, self)
        self.text.setWordWrap(True)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.addWidget(self.text)
        self._body = body
        self._buttons: QHBoxLayout | None = None
        for label, action in choices:
            self.add_choice(label, action)
        layout.addLayout(body, 1)

        self.close_button = QToolButton(self)
        self.close_button.setIcon(QgsApplication.getThemeIcon("/mIconClose.svg"))
        self.close_button.setAutoRaise(True)
        self.close_button.clicked.connect(self.dismiss)
        layout.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignTop)

    def add_choice(self, label: str, action: Callable[[], None]) -> None:
        """A button that closes the card and runs `action`."""
        if self._buttons is None:
            self._buttons = QHBoxLayout()
            self._buttons.addStretch(1)
            self._body.addLayout(self._buttons)
        button = QPushButton(label, self)
        button.clicked.connect(lambda _checked=False, a=action: self._choose(a))
        self._buttons.addWidget(button)
        self.has_choices = True

    def _choose(self, action: Callable[[], None]) -> None:
        self.dismiss()
        action()

    def dismiss(self) -> None:
        self.hide()
        self.closed.emit(self)
        self.deleteLater()


class NoticePanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.layout_.setSpacing(4)
        self.cards: list[NoticeCard] = []
        self.hide()

    def show_notice(
        self,
        text: str,
        level: Qgis.MessageLevel = Qgis.MessageLevel.Info,
        *,
        title: str = "",
        choices: list[tuple[str, Callable[[], None]]] | None = None,
        seconds: int = 0,
    ) -> NoticeCard:
        """Adds a card; `seconds` > 0 closes it by itself."""
        card = NoticeCard(title, text, level, choices or [], self)
        card.closed.connect(self._forget)
        self.cards.append(card)
        self.layout_.addWidget(card)
        if seconds > 0:
            timer = QTimer(card)  # dies with the card
            timer.setSingleShot(True)
            timer.timeout.connect(card.dismiss)
            timer.start(seconds * 1000)
        # Oldest cards without choices go first when there are too many.
        while len(self.cards) > MAX_CARDS:
            others = [c for c in self.cards if c is not card]
            old = next((c for c in others if not c.has_choices), others[0])
            old.dismiss()
        self.show()
        return card

    def _forget(self, card: NoticeCard) -> None:
        if card in self.cards:
            self.cards.remove(card)
        self.setVisible(bool(self.cards))
