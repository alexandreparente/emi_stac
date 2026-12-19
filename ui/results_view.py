# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.PyQt.QtCore import QEvent, QPoint, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtWidgets import QAbstractItemView, QListView, QToolTip

from emi_stac.ui.result_delegate import ACTION_DOWNLOAD, ACTION_VIEW, ResultDelegate
from emi_stac.ui.results_model import ITEM_ROLE
from emi_stac.utils.compat import event_position
from emi_stac.utils.i18n import TranslatableMixin

VISIBLE_DEBOUNCE_MS = 120


class ResultsView(TranslatableMixin, QListView):
    """Result cards; thumbnails are requested for the visible rows only."""

    visibleRowsChanged = pyqtSignal(int, int)
    viewRequested = pyqtSignal(object)
    detailsRequested = pyqtSignal(object)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.card_delegate = ResultDelegate(self)
        self.setItemDelegate(self.card_delegate)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(VISIBLE_DEBOUNCE_MS)
        self._timer.timeout.connect(self._emit_visible)
        self.verticalScrollBar().valueChanged.connect(self._timer.start)
        self.doubleClicked.connect(self._on_double_click)

    def setModel(self, model) -> None:
        super().setModel(model)
        model.modelReset.connect(self._timer.start)
        model.rowsInserted.connect(self._timer.start)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._timer.start()

    def _action_at(self, pos: QPoint, *, enabled_only: bool = True):
        index = self.indexAt(pos)
        if not index.isValid():
            return index, None
        action = self.card_delegate.action_at(self.visualRect(index), pos)
        item = index.data(ITEM_ROLE)
        if enabled_only and action and not self.card_delegate.enabled(item, action):
            return index, None
        return index, action

    def mouseMoveEvent(self, event) -> None:
        index, action = self._action_at(event_position(event))
        hover = (index.row(), action) if action else None
        if hover != self.card_delegate.hover:
            self.card_delegate.hover = hover
            self.viewport().update()
        cursor = (
            Qt.CursorShape.PointingHandCursor if action else Qt.CursorShape.ArrowCursor
        )
        self.viewport().setCursor(cursor)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self.card_delegate.hover = None
        self.viewport().update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        index, action = self._action_at(event_position(event))
        if action and event.button() == Qt.MouseButton.LeftButton:
            item = index.data(ITEM_ROLE)
            self.setCurrentIndex(index)
            if action == ACTION_VIEW:
                self.viewRequested.emit(item)
            elif action == ACTION_DOWNLOAD:
                self.detailsRequested.emit(item)
            return
        super().mouseReleaseEvent(event)

    def viewportEvent(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            index, action = self._action_at(event.pos(), enabled_only=False)
            tips = {
                ACTION_VIEW: self.tr("View on map (natural color)"),
                ACTION_DOWNLOAD: self.tr("Choose files to download"),
            }
            if action:
                tip = tips[action]
                if not self.card_delegate.enabled(index.data(ITEM_ROLE), action):
                    tip = self.tr(
                        "Nothing to show in natural color: no image or red, "
                        "green and blue bands."
                    )
                QToolTip.showText(event.globalPos(), tip, self)
                return True
        return super().viewportEvent(event)

    def _on_double_click(self, index) -> None:
        item = index.data(ITEM_ROLE)
        if item is not None:
            self.detailsRequested.emit(item)

    def _emit_visible(self) -> None:
        model = self.model()
        if model is None or model.rowCount() == 0:
            return
        height = self.viewport().rect().height()
        first = self.indexAt(QPoint(1, 1))
        last = self.indexAt(QPoint(1, height - 2))
        start = first.row() if first.isValid() else 0
        end = last.row() if last.isValid() else model.rowCount() - 1
        self.visibleRowsChanged.emit(start, end)
