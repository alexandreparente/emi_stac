# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Index formulas written with band names, such as (nir - red) / (nir + red).

They are checked with the parser of the QGIS raster calculator, where a band
is written "name@1".
"""

import re

from qgis.analysis import QgsRasterCalcNode
from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.core.recipes import FUNCTIONS, IDENTIFIER, KEYWORDS, formula_bands

MAX_LENGTH = 300
ALLOWED = re.compile(r"^[A-Za-z0-9_.\s+\-*/^(),<>=!]*$")


def _tr(text: str) -> str:
    return QCoreApplication.translate("emiSTAC", text)


def qgis_expression(formula: str) -> str:
    """The formula in raster calculator syntax: bands become "name@1"."""

    def band(match: re.Match) -> str:
        name = match.group(0)
        if name.lower() in FUNCTIONS + KEYWORDS:
            return name
        return f'"{name}@1"'

    return IDENTIFIER.sub(band, formula)


def check_formula(formula: str) -> str:
    """Empty when the formula is valid, otherwise the reason."""
    text = formula.strip()
    if not text:
        return _tr("Enter a formula.")
    if len(text) > MAX_LENGTH:
        return _tr("The formula is too long.")
    if not ALLOWED.match(text):
        return _tr("Use band names, numbers, operators and parentheses only.")
    if not formula_bands(text):
        return _tr("Use at least one band.")
    if QgsRasterCalcNode.parseRasterCalcString(qgis_expression(text), "") is None:
        return _tr("The formula is not valid.")
    return ""


def muparser_expression(formula: str) -> str:
    """The formula for the GDAL expression pixel function (muparser)."""

    def word(match: re.Match) -> str:
        name = match.group(0)
        return {"and": "&&", "or": "||"}.get(name.lower(), name)

    text = IDENTIFIER.sub(word, formula.strip())
    return re.sub(r"(?<![<>!=])=(?!=)", "==", text)
