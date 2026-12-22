# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Compositions and indices shown in the details page.

The plugin ships built-in recipes; the user can hide, reorder and edit them
and add new ones. Settings keep, per kind, the ordered list of entries: a
built-in entry stores its recipe only when the user changed it.
"""

import json
import re
import uuid
from dataclasses import asdict, dataclass, field, replace

from qgis.core import QgsColorRamp, QgsStyle, QgsSymbolLayerUtils
from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.utils import settings

RGB = "rgb"
INDEX = "index"
KINDS = (RGB, INDEX)
DEFAULT_RAMP = {"style": "RdYlGn"}

IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
FUNCTIONS = (
    "sqrt",
    "abs",
    "ln",
    "log10",
    "sin",
    "cos",
    "tan",
    "asin",
    "acos",
    "atan",
    "min",
    "max",
    "if",
)
KEYWORDS = ("and", "or")
# Display names of the common band names, used in tooltips.
BAND_NAMES = {
    "coastal": "Coastal",
    "blue": "Blue",
    "green": "Green",
    "red": "Red",
    "yellow": "Yellow",
    "rededge": "Red edge",
    "nir": "NIR",
    "nir08": "NIR",
    "swir16": "SWIR1",
    "swir22": "SWIR2",
}


def formula_bands(formula: str) -> tuple[str, ...]:
    """Band names of a formula, in order of appearance."""
    names: list[str] = []
    for name in IDENTIFIER.findall(formula):
        if name.lower() in FUNCTIONS + KEYWORDS:
            continue
        if name not in names:
            names.append(name)
    return tuple(names)


@dataclass(frozen=True)
class Recipe:
    """A colour composition (three bands) or an index (a band formula)."""

    key: str
    kind: str
    name: str
    bands: tuple[str, ...] = ()
    formula: str = ""
    title: str = ""
    minimum: float = -1.0
    maximum: float = 1.0
    ramp: dict = field(default_factory=lambda: dict(DEFAULT_RAMP), compare=False)
    builtin: bool = False
    visible: bool = True

    @property
    def is_index(self) -> bool:
        return self.kind == INDEX

    @property
    def band_names(self) -> tuple[str, ...]:
        return formula_bands(self.formula) if self.is_index else self.bands

    def tooltip(self) -> str:
        if not self.is_index:
            return " · ".join(self.bands)
        expression = IDENTIFIER.sub(
            lambda m: BAND_NAMES.get(m.group(0), m.group(0)), self.formula
        ).replace("-", "\u2212")
        line = f"{self.name} = {expression}"
        return f"{self.title}\n{line}" if self.title else line

    def content(self) -> dict:
        """Fields the user can edit."""
        data = asdict(self)
        for key in ("key", "kind", "builtin", "visible"):
            data.pop(key)
        data["bands"] = list(self.bands)
        return data

    @classmethod
    def from_content(cls, key: str, kind: str, data: dict, **extra) -> "Recipe":
        return cls(
            key=key,
            kind=kind,
            name=str(data.get("name", "")) or key,
            bands=tuple(str(b) for b in data.get("bands", ())),
            formula=str(data.get("formula", "")),
            title=str(data.get("title", "")),
            minimum=float(data.get("minimum", -1.0)),
            maximum=float(data.get("maximum", 1.0)),
            ramp=dict(data.get("ramp") or DEFAULT_RAMP),
            **extra,
        )


def color_ramp(spec: dict) -> QgsColorRamp | None:
    """Ramp of a recipe: a QGIS style ramp by name, or a saved ramp."""
    if "style" in spec:
        ramp = QgsStyle.defaultStyle().colorRamp(str(spec["style"]))
    else:
        ramp = QgsSymbolLayerUtils.loadColorRamp(spec)
    return ramp or QgsStyle.defaultStyle().colorRamp(DEFAULT_RAMP["style"])


def ramp_spec(ramp: QgsColorRamp) -> dict:
    return QgsSymbolLayerUtils.colorRampToVariant("", ramp)


def _rgb(key: str, name: str, bands: tuple[str, str, str]) -> Recipe:
    return Recipe(key, RGB, name, bands=bands, builtin=True)


def _index(
    key: str,
    name: str,
    title: str,
    formula: str,
    minimum: float,
    maximum: float,
    ramp: str,
) -> Recipe:
    return Recipe(
        key,
        INDEX,
        name,
        formula=formula,
        title=title,
        minimum=minimum,
        maximum=maximum,
        ramp={"style": ramp},
        builtin=True,
    )


def builtin_recipes(kind: str) -> list[Recipe]:
    if kind == RGB:
        return [
            _rgb(
                "natural_color",
                QCoreApplication.translate("EmiSTAC", "Natural color"),
                ("red", "green", "blue"),
            ),
            _rgb(
                "false_color",
                QCoreApplication.translate("EmiSTAC", "False color (infrared)"),
                ("nir", "red", "green"),
            ),
            _rgb(
                "swir",
                QCoreApplication.translate("EmiSTAC", "Short-wave infrared"),
                ("swir22", "nir", "red"),
            ),
            _rgb(
                "vegetation_analysis",
                QCoreApplication.translate("EmiSTAC", "Vegetation analysis"),
                ("swir16", "nir", "red"),
            ),
            _rgb(
                "agriculture",
                QCoreApplication.translate("EmiSTAC", "Agriculture"),
                ("swir16", "nir", "blue"),
            ),
            _rgb(
                "swir_red",
                QCoreApplication.translate(
                    "EmiSTAC", "Short-wave infrared (SWIR2, SWIR1, red)"
                ),
                ("swir22", "swir16", "red"),
            ),
        ]
    return [
        _index(
            "ndvi",
            "NDVI",
            QCoreApplication.translate(
                "EmiSTAC", "Normalized Difference Vegetation Index"
            ),
            "(nir - red) / (nir + red)",
            -0.2,
            0.9,
            "RdYlGn",
        ),
        _index(
            "ndwi",
            "NDWI",
            QCoreApplication.translate("EmiSTAC", "Normalized Difference Water Index"),
            "(green - nir) / (green + nir)",
            -0.6,
            0.6,
            "BrBG",
        ),
        _index(
            "ndmi",
            "NDMI",
            QCoreApplication.translate(
                "EmiSTAC", "Normalized Difference Moisture Index"
            ),
            "(nir - swir16) / (nir + swir16)",
            -1.0,
            1.0,
            "BrBG",
        ),
        _index(
            "nbr",
            "NBR",
            QCoreApplication.translate("EmiSTAC", "Normalized Burn Ratio"),
            "(nir - swir22) / (nir + swir22)",
            -0.5,
            0.8,
            "RdYlGn",
        ),
        _index(
            "nbr2",
            "NBR2",
            QCoreApplication.translate("EmiSTAC", "Normalized Burn Ratio 2"),
            "(swir16 - swir22) / (swir16 + swir22)",
            -0.2,
            0.5,
            "RdYlGn",
        ),
        _index(
            "mirbi",
            "MIRBI",
            QCoreApplication.translate("EmiSTAC", "Mid-Infrared Burn Index"),
            "10 * swir22 - 9.8 * swir16 + 2",
            1.0,
            2.25,
            "YlOrRd",
        ),
        _index(
            "ndbi",
            "NDBI",
            QCoreApplication.translate(
                "EmiSTAC", "Normalized Difference Built-up Index"
            ),
            "(swir16 - nir) / (swir16 + nir)",
            -1.0,
            1.0,
            "YlOrRd",
        ),
    ]


def builtin(kind: str, key: str) -> Recipe | None:
    return next((r for r in builtin_recipes(kind) if r.key == key), None)


def _settings_key(kind: str) -> str:
    return f"recipes/{kind}"


def load(kind: str) -> list[Recipe]:
    """All recipes of a kind in the user's order; new built-ins at the end."""
    defaults = {r.key: r for r in builtin_recipes(kind)}
    try:
        entries = json.loads(settings.value(_settings_key(kind), "", str) or "[]")
    except ValueError:
        entries = []
    recipes: list[Recipe] = []
    seen: set[str] = set()
    for entry in entries if isinstance(entries, list) else []:
        key = str(entry.get("key", "")) if isinstance(entry, dict) else ""
        if not key or key in seen:
            continue
        default = defaults.get(key)
        content = entry.get("recipe")
        visible = bool(entry.get("visible", True))
        if isinstance(content, dict):
            recipe = Recipe.from_content(
                key, kind, content, builtin=default is not None, visible=visible
            )
        elif default is not None:
            recipe = replace(default, visible=visible)
        else:
            continue
        recipes.append(recipe)
        seen.add(key)
    recipes.extend(r for key, r in defaults.items() if key not in seen)
    return recipes


def save(kind: str, recipes: list[Recipe]) -> None:
    entries = []
    for recipe in recipes:
        entry: dict = {"key": recipe.key, "visible": recipe.visible}
        default = builtin(kind, recipe.key)
        if default is None or recipe.content() != default.content():
            entry["recipe"] = recipe.content()
        entries.append(entry)
    settings.set_value(_settings_key(kind), json.dumps(entries))


def reset(kind: str) -> None:
    settings.set_value(_settings_key(kind), "")


def current(kind: str, key: str) -> Recipe | None:
    """The user's version of a recipe (edited or not), else the built-in."""
    return next((r for r in load(kind) if r.key == key), None) or builtin(kind, key)


def visible(kind: str) -> list[Recipe]:
    return [r for r in load(kind) if r.visible]


def is_modified(recipe: Recipe) -> bool:
    default = builtin(recipe.kind, recipe.key)
    return default is not None and recipe.content() != default.content()


def new_key() -> str:
    return f"user-{uuid.uuid4().hex[:8]}"
