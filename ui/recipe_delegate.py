# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Rows of the composition and index lists, with their action icons."""

from qgis.PyQt.QtCore import QEvent, QRect, QSize, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor, QPalette
from qgis.PyQt.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QToolTip

from emi_stac.core import recipes
from emi_stac.ui.result_delegate import tinted
from emi_stac.utils.i18n import TranslatableMixin
from emi_stac.utils.icons import icon, vendor_icon

RECIPE_ROLE = Qt.ItemDataRole.UserRole
ROW_HEIGHT = 34
ICON_SIZE = 16
ACTION_SIZE = 26
PADDING = 10
DISABLED_OPACITY = 0.3

VISIBLE = "visible"
UP = "up"
DOWN = "down"
EDIT = "edit"
LAST = "last"  # lock, restore or remove, depending on the recipe
ACTIONS = (VISIBLE, UP, DOWN, EDIT, LAST)


class RecipeDelegate(TranslatableMixin, QStyledItemDelegate):
    """Name and bands or formula, then visible, up, down, edit and lock icons."""

    actionTriggered = pyqtSignal(int, str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.icons = {
            name: vendor_icon(name)
            for name in (
                "chevron-up",
                "chevron-down",
                "edit",
                "restore",
                "trash",
            )
        }
        for name in ("eye", "eye-slash", "lock"):
            self.icons[name] = icon(name)
        self.hover: tuple[int, str] | None = None

    def sizeHint(self, option, index) -> QSize:  # noqa: ARG002
        return QSize(200, ROW_HEIGHT)

    @staticmethod
    def action_rects(rect: QRect) -> dict[str, QRect]:
        top = rect.top() + (rect.height() - ACTION_SIZE) // 2
        right = rect.right() - PADDING
        rects = {}
        for i, name in enumerate(reversed(ACTIONS)):
            left = right - (i + 1) * ACTION_SIZE + 1
            rects[name] = QRect(left, top, ACTION_SIZE, ACTION_SIZE)
        return rects

    def _icon_name(self, action: str, recipe) -> str:
        if action == VISIBLE:
            return "eye" if recipe.visible else "eye-slash"
        if action == LAST:
            if not recipe.builtin:
                return "trash"
            return "restore" if recipes.is_modified(recipe) else "lock"
        return {UP: "chevron-up", DOWN: "chevron-down", EDIT: "edit"}[action]

    def tooltip(self, action: str, recipe) -> str:
        if action == VISIBLE:
            return (
                self.tr("Shown in the image details")
                if recipe.visible
                else self.tr("Hidden from the image details")
            )
        if action == LAST:
            if not recipe.builtin:
                return self.tr("Remove")
            if recipes.is_modified(recipe):
                return self.tr("Restore default")
            return self.tr("Built-in")
        return {
            UP: self.tr("Move up"),
            DOWN: self.tr("Move down"),
            EDIT: self.tr("Edit"),
        }[action]

    @staticmethod
    def enabled(action: str, row: int, count: int, recipe) -> bool:
        if action == UP:
            return row > 0
        if action == DOWN:
            return row < count - 1
        if action == LAST:
            return not recipe.builtin or recipes.is_modified(recipe)
        return True

    def paint(self, painter, option, index) -> None:
        recipe = index.data(RECIPE_ROLE)
        if recipe is None:
            super().paint(painter, option, index)
            return
        painter.save()
        style = option.widget.style() if option.widget else QApplication.style()
        style.drawPrimitive(
            QStyle.PrimitiveElement.PE_PanelItemViewItem, option, painter, option.widget
        )
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        # thin separator between rows, as in a table
        line = QColor(option.palette.color(QPalette.ColorRole.Mid))
        line.setAlpha(90)
        painter.setPen(line)
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        group = (
            QPalette.ColorGroup.Active
            if option.state & QStyle.StateFlag.State_Active
            else QPalette.ColorGroup.Inactive
        )
        text_role = (
            QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        )
        text_color = option.palette.color(group, text_role)
        muted = QColor(text_color)
        muted.setAlphaF(0.6)
        if not recipe.visible:
            text_color = muted

        rects = self.action_rects(option.rect)
        text_rect = QRect(
            option.rect.left() + PADDING,
            option.rect.top(),
            rects[VISIBLE].left() - option.rect.left() - 2 * PADDING,
            option.rect.height(),
        )
        metrics = option.fontMetrics
        name = recipe.name
        if recipes.is_modified(recipe):
            name += " " + self.tr("(edited)")
        name_width = min(metrics.horizontalAdvance(name) + 2, text_rect.width())
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        painter.setPen(text_color)
        painter.drawText(
            QRect(text_rect.left(), text_rect.top(), name_width, text_rect.height()),
            flags,
            metrics.elidedText(name, Qt.TextElideMode.ElideRight, name_width),
        )
        rest = text_rect.width() - name_width
        if rest > 0:
            painter.setPen(muted)
            painter.drawText(
                QRect(
                    text_rect.left() + name_width,
                    text_rect.top(),
                    rest,
                    text_rect.height(),
                ),
                flags,
                metrics.elidedText(
                    f" — {summary(recipe)}", Qt.TextElideMode.ElideRight, rest
                ),
            )

        count = index.model().rowCount()
        offset = (ACTION_SIZE - ICON_SIZE) // 2
        for action, area in rects.items():
            enabled = self.enabled(action, index.row(), count, recipe)
            if enabled and self.hover == (index.row(), action):
                hover = QColor(option.palette.color(QPalette.ColorRole.Highlight))
                hover.setAlpha(40)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(hover)
                painter.drawRoundedRect(area, 4, 4)
            target = area.adjusted(offset, offset, -offset, -offset)
            source = self.icons[self._icon_name(action, recipe)]
            painter.setOpacity(1.0 if enabled or action == LAST else DISABLED_OPACITY)
            if selected:
                painter.drawPixmap(target, tinted(source, ICON_SIZE, text_color))
            else:
                source.paint(painter, target)
            painter.setOpacity(1.0)
        painter.restore()

    def action_at(self, rect: QRect, pos) -> str:
        return next(
            (
                name
                for name, area in self.action_rects(rect).items()
                if area.contains(pos)
            ),
            "",
        )

    def editorEvent(self, event, model, option, index) -> bool:
        kind = event.type()
        if kind == QEvent.Type.MouseMove:
            hover = (index.row(), self.action_at(option.rect, event.pos()))
            if hover != self.hover:
                self.hover = hover
                if option.widget is not None:
                    option.widget.viewport().update()
            return False
        if (
            kind == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
        ):
            action = self.action_at(option.rect, event.pos())
            recipe = index.data(RECIPE_ROLE)
            if action and recipe is not None:
                if self.enabled(action, index.row(), model.rowCount(), recipe):
                    self.actionTriggered.emit(index.row(), action)
                return True
        return super().editorEvent(event, model, option, index)

    def helpEvent(self, event, view, option, index) -> bool:
        recipe = index.data(RECIPE_ROLE)
        action = self.action_at(option.rect, event.pos())
        if recipe is not None and event.type() == QEvent.Type.ToolTip:
            text = self.tooltip(action, recipe) if action else recipe.tooltip()
            QToolTip.showText(event.globalPos(), text, view)
            return True
        return super().helpEvent(event, view, option, index)


def summary(recipe) -> str:
    if recipe.is_index:
        return recipe.formula
    return "R {} · G {} · B {}".format(*recipe.bands)
