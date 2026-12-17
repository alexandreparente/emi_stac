# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.PyQt.QtCore import QAbstractListModel, QModelIndex, Qt

from emi_stac.core.thumbnail_loader import ThumbnailLoader
from emi_stac.models.item import Item

ITEM_ROLE = Qt.ItemDataRole.UserRole + 1
THUMBNAIL_STATE_ROLE = Qt.ItemDataRole.UserRole + 2
STATE_LOADING = "loading"
STATE_NONE = "none"


class ResultsModel(QAbstractListModel):
    def __init__(self, loader: ThumbnailLoader, parent=None) -> None:
        super().__init__(parent)
        self.loader = loader
        self._items: list[Item] = []
        self._rows: dict[str, int] = {}
        loader.loaded.connect(self._on_thumbnail)
        loader.failed.connect(self._on_thumbnail)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._items)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self._items):
            return None
        item = self._items[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return item.title
        if role == Qt.ItemDataRole.ToolTipRole:
            return item.uid
        if role == ITEM_ROLE:
            return item
        if role == Qt.ItemDataRole.DecorationRole:
            return self.loader.cached(item.uid)
        if role == THUMBNAIL_STATE_ROLE:
            if item.thumbnail is None or self.loader.has_failed(item.uid):
                return STATE_NONE
            return STATE_LOADING
        return None

    def item(self, row: int) -> Item | None:
        return self._items[row] if 0 <= row < len(self._items) else None

    @property
    def items(self) -> list[Item]:
        return list(self._items)

    def set_items(self, items: list[Item]) -> None:
        self.beginResetModel()
        self._items = list(items)
        self._rows = {it.uid: i for i, it in enumerate(self._items)}
        self.endResetModel()

    def append_items(self, items: list[Item]) -> None:
        new = [it for it in items if it.uid not in self._rows]
        if not new:
            return
        first = len(self._items)
        self.beginInsertRows(QModelIndex(), first, first + len(new) - 1)
        for offset, item in enumerate(new):
            self._items.append(item)
            self._rows[item.uid] = first + offset
        self.endInsertRows()

    def clear(self) -> None:
        self.set_items([])

    def _on_thumbnail(self, key: str, *_args) -> None:
        row = self._rows.get(key)
        if row is not None:
            index = self.index(row)
            self.dataChanged.emit(index, index)
