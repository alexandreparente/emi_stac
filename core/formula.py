# EmiSTAC - search, preview, download and load STAC assets in QGIS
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
        return QCoreApplication.translate("emiSTAC", "Enter a formula.")
    if len(text) > MAX_LENGTH:
        return QCoreApplication.translate("emiSTAC", "The formula is too long.")
    if not ALLOWED.match(text):
        return QCoreApplication.translate(
            "emiSTAC", "Use band names, numbers, operators and parentheses only."
        )
    if not formula_bands(text):
        return QCoreApplication.translate("emiSTAC", "Use at least one band.")
    if QgsRasterCalcNode.parseRasterCalcString(qgis_expression(text), "") is None:
        return QCoreApplication.translate("emiSTAC", "The formula is not valid.")
    return ""


IF_CALL = re.compile(r"\bif\s*\(", re.IGNORECASE)


def _split_arguments(text: str) -> list[str]:
    parts, depth, start = [], 0, 0
    for i, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


def _replace_if(text: str) -> str:
    """if(a, b, c), as the raster calculator writes it, becomes (a ? b : c)."""
    match = IF_CALL.search(text)
    if match is None:
        return text
    depth, end = 1, match.end()
    while end < len(text) and depth:
        depth += {"(": 1, ")": -1}.get(text[end], 0)
        end += 1
    arguments = _split_arguments(text[match.end() : end - 1])
    if depth or len(arguments) != 3:  # noqa: PLR2004
        return text
    a, b, c = (_replace_if(part.strip()) for part in arguments)
    return f"{text[: match.start()]}(({a}) ? ({b}) : ({c})){_replace_if(text[end:])}"


def muparser_expression(formula: str) -> str:
    """The formula for the GDAL expression pixel function (muparser)."""

    def word(match: re.Match) -> str:
        name = match.group(0)
        return {"and": "&&", "or": "||"}.get(name.lower(), name)

    text = IDENTIFIER.sub(word, _replace_if(formula.strip()))
    return re.sub(r"(?<![<>!=])=(?!=)", "==", text)
