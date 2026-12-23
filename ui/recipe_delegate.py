# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Rows of the composition and index lists, with their action icons."""

from qgis.PyQt.QtCore import QRect, Qt
from qgis.PyQt.QtGui import QColor

from emi_stac.core import recipes
from emi_stac.ui.widgets.action_list import ActionRowDelegate
from emi_stac.utils.i18n import TranslatableMixin
from emi_stac.utils.icons import icon, vendor_icon

RECIPE_ROLE = Qt.ItemDataRole.UserRole

VISIBLE = "visible"
UP = "up"
DOWN = "down"
EDIT = "edit"
LAST = "last"  # lock, restore or remove, depending on the recipe
ACTIONS = (VISIBLE, UP, DOWN, EDIT, LAST)


class RecipeDelegate(TranslatableMixin, ActionRowDelegate):
    """Name and bands or formula, then visible, up, down, edit and lock icons."""

    ACTIONS = ACTIONS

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

    def has_row(self, index) -> bool:
        return index.data(RECIPE_ROLE) is not None

    def action_icon(self, index, action: str):
        return self.icons[self._icon_name(action, index.data(RECIPE_ROLE))]

    def action_enabled(self, index, action: str) -> bool:
        count = index.model().rowCount()
        return self.enabled(action, index.row(), count, index.data(RECIPE_ROLE))

    def action_opacity(self, index, action: str, *, enabled: bool) -> float:
        # The lock of a built-in recipe stays readable.
        if action == LAST:
            return 1.0
        return super().action_opacity(index, action, enabled=enabled)

    def action_tooltip(self, index, action: str) -> str:
        return self.tooltip(action, index.data(RECIPE_ROLE))

    def row_tooltip(self, index) -> str:
        return index.data(RECIPE_ROLE).tooltip()

    def paint_text(self, painter, option, index, rect: QRect, color: QColor) -> None:
        recipe = index.data(RECIPE_ROLE)
        muted = QColor(color)
        muted.setAlphaF(0.6)
        metrics = option.fontMetrics
        name = recipe.name
        if recipes.is_modified(recipe):
            name += " " + self.tr("(edited)")
        name_width = min(metrics.horizontalAdvance(name) + 2, rect.width())
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        painter.setPen(color if recipe.visible else muted)
        painter.drawText(
            QRect(rect.left(), rect.top(), name_width, rect.height()),
            flags,
            metrics.elidedText(name, Qt.TextElideMode.ElideRight, name_width),
        )
        rest = rect.width() - name_width
        if rest > 0:
            painter.setPen(muted)
            painter.drawText(
                QRect(rect.left() + name_width, rect.top(), rest, rect.height()),
                flags,
                metrics.elidedText(
                    f" — {summary(recipe)}", Qt.TextElideMode.ElideRight, rest
                ),
            )


def summary(recipe) -> str:
    if recipe.is_index:
        return recipe.formula
    return "R {} · G {} · B {}".format(*recipe.bands)
