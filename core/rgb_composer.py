# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Natural color: visual asset, or a VRT stacking red, green and blue."""

import fnmatch
import json
from dataclasses import dataclass, field
from pathlib import Path

from osgeo import gdal, osr
from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.models.asset import Asset, LayerKind
from emi_stac.models.item import Item

RULES_PATH = Path(__file__).resolve().parent.parent / "data" / "rgb_rules.json"
VISUAL_KEYS = ("visual", "TCI", "tci", "true_color", "truecolor", "rgb")
COLORS = ("red", "green", "blue")


@dataclass
class RgbSelection:
    visual: Asset | None = None
    bands: list[Asset] = field(default_factory=list)
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.visual is not None or len(self.bands) == len(COLORS)


def load_rules(path: Path = RULES_PATH) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("rules", {})
    except (OSError, ValueError):
        return {}


def _is_raster(asset: Asset) -> bool:
    return asset.layer_kind == LayerKind.RASTER


def find_visual(item: Item) -> Asset | None:
    for asset in item.assets.values():
        if asset.has_role("visual") and _is_raster(asset):
            return asset
    for key in VISUAL_KEYS:
        asset = item.assets.get(key)
        if asset and _is_raster(asset):
            return asset
    return None


PREVIEW_ROLES = ("thumbnail", "overview")


def single_image(item: Item) -> Asset | None:
    """The only raster of the item, e.g. a panchromatic band or a mosaic."""
    rasters = [
        a
        for a in item.assets.values()
        if _is_raster(a) and not a.has_role(*PREVIEW_ROLES)
    ]
    return rasters[0] if len(rasters) == 1 else None


def _resolution(asset: Asset) -> float:
    return asset.gsd if asset.gsd is not None else float("inf")


def find_by_common_name(item: Item) -> list[Asset]:
    """Single-band raster assets named red, green, blue (eo:bands or bands)."""
    found: dict[str, Asset] = {}
    for asset in item.assets.values():
        if not _is_raster(asset) or len(asset.bands) != 1:
            continue
        name = asset.bands[0].common_name
        if name in COLORS:
            current = found.get(name)
            if current is None or _resolution(asset) < _resolution(current):
                found[name] = asset
    return [found[c] for c in COLORS] if len(found) == len(COLORS) else []


def find_by_rules(item: Item, rules: dict) -> list[Asset]:
    collection = item.collection.lower()
    for pattern, mapping in rules.items():
        if not fnmatch.fnmatch(collection, pattern.lower()):
            continue
        chosen = []
        for color in COLORS:
            asset = next(
                (item.assets[k] for k in mapping.get(color, []) if k in item.assets),
                None,
            )
            if asset is None or not _is_raster(asset):
                break
            chosen.append(asset)
        if len(chosen) == len(COLORS):
            return chosen
    return []


def select_rgb(item: Item, rules: dict | None = None) -> RgbSelection:
    visual = find_visual(item)
    if visual is not None:
        return RgbSelection(visual=visual)
    bands = find_by_common_name(item) or find_by_rules(
        item, load_rules() if rules is None else rules
    )
    if bands:
        return RgbSelection(bands=bands)
    return RgbSelection(
        reason=QCoreApplication.translate(
            "EmiSTAC",
            "No visual asset and no red, green and blue bands were found "
            "(eo:common_name or the collection rules).",
        )
    )


def build_vrt(paths: list[str], output: str) -> str:
    """Stack the three bands; raises RuntimeError with a readable reason."""
    resolutions = set()
    reference = None
    for path in paths:
        dataset = gdal.Open(path)
        if dataset is None:
            raise RuntimeError(
                QCoreApplication.translate("EmiSTAC", "Could not open {path}").format(
                    path=path
                )
            )
        srs = osr.SpatialReference(wkt=dataset.GetProjection())
        if reference is None:
            reference = srs
        elif not srs.IsSame(reference):
            raise RuntimeError(
                QCoreApplication.translate(
                    "EmiSTAC", "The red, green and blue bands use different CRSs."
                )
            )
        transform = dataset.GetGeoTransform()
        resolutions.add((abs(transform[1]), abs(transform[5])))
        dataset = None
    options = gdal.BuildVRTOptions(
        separate=True,
        resolution="highest" if len(resolutions) > 1 else "average",
    )
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    vrt = gdal.BuildVRT(output, paths, options=options)
    if vrt is None:
        raise RuntimeError(
            QCoreApplication.translate("EmiSTAC", "GDAL could not build the VRT.")
        )
    vrt.FlushCache()
    vrt = None
    return output
