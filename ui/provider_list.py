# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Default STAC connections, each restored on its own."""

from qgis.PyQt.QtCore import QRect, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor, QIcon
from qgis.PyQt.QtWidgets import QListWidgetItem, QVBoxLayout, QWidget

from emi_stac.core.default_providers import (
    DEFAULT_PROVIDERS,
    add_provider,
    provider_exists,
)
from emi_stac.ui.widgets.action_list import ActionRowDelegate, TitledList
from emi_stac.utils.i18n import TranslatableMixin
from emi_stac.utils.icons import vendor_icon

PROVIDER_ROLE = Qt.ItemDataRole.UserRole  # (name, url)
EXISTS_ROLE = Qt.ItemDataRole.UserRole + 1
RESTORE = "restore"


class ProviderDelegate(TranslatableMixin, ActionRowDelegate):
    """Connection name and a restore icon, inactive when it exists."""

    ACTIONS = (RESTORE,)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.icon = vendor_icon("redo")

    def action_icon(self, index, action: str) -> QIcon:  # noqa: ARG002
        return self.icon

    def action_enabled(self, index, action: str) -> bool:  # noqa: ARG002
        return not index.data(EXISTS_ROLE)

    def action_tooltip(self, index, action: str) -> str:  # noqa: ARG002
        if index.data(EXISTS_ROLE):
            return self.tr("This connection already exists")
        return self.tr("Restore this connection")

    def row_tooltip(self, index) -> str:
        name, url = index.data(PROVIDER_ROLE)
        return f"{name}\n{url}"

    def paint_text(self, painter, option, index, rect: QRect, color: QColor) -> None:
        name, _url = index.data(PROVIDER_ROLE)
        painter.setPen(color)
        painter.drawText(
            rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            option.fontMetrics.elidedText(
                name, Qt.TextElideMode.ElideRight, rect.width()
            ),
        )


class ProviderList(TranslatableMixin, QWidget):
    """Table of the default connections; restoring adds one at a time."""

    restored = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        frame = TitledList(self.tr("Default connections"), len(DEFAULT_PROVIDERS), self)
        self.header = frame.header
        self.list = frame.list
        self.delegate = ProviderDelegate(self.list)
        self.list.setItemDelegate(self.delegate)
        self.delegate.actionTriggered.connect(lambda row, _action: self.restore(row))
        for provider in DEFAULT_PROVIDERS:
            item = QListWidgetItem()
            item.setData(PROVIDER_ROLE, provider)
            self.list.addItem(item)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(frame)
        self.refresh()

    def refresh(self) -> None:
        for row in range(self.list.count()):
            item = self.list.item(row)
            item.setData(EXISTS_ROLE, provider_exists(*item.data(PROVIDER_ROLE)))

    def restore(self, row: int) -> None:
        name, url = self.list.item(row).data(PROVIDER_ROLE)
        if add_provider(name, url):
            self.restored.emit(name)
        self.refresh()
