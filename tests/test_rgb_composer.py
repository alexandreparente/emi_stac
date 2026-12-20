# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import numpy as np
from osgeo import gdal, osr

from emi_stac.core.rgb_composer import build_vrt, find_by_rules, load_rules, select_rgb
from emi_stac.models.item import Item


def test_visual_first(load_fixture):
    selection = select_rgb(Item.from_dict(load_fixture("item_earth_search_s2.json")))
    assert selection.visual is not None
    assert selection.visual.key == "visual"


def test_common_names(load_fixture):
    selection = select_rgb(
        Item.from_dict(load_fixture("item_planetary_computer_landsat.json"))
    )
    assert [a.key for a in selection.bands] == ["red", "green", "blue"]


def test_best_resolution_band(load_fixture):
    selection = select_rgb(Item.from_dict(load_fixture("item_copernicus_s2.json")))
    assert selection.bands[0].key == "B04_10m"


def test_rules_fallback(load_fixture):
    item = Item.from_dict(load_fixture("item_bdc_cbers.json"))
    bands = find_by_rules(item, load_rules())
    assert [a.key for a in bands] == ["BAND15", "BAND14", "BAND13"]


def test_reason_when_missing():
    selection = select_rgb(Item.from_dict({"id": "x", "assets": {}}), {})
    assert selection.visual is None
    assert not selection.bands
    assert selection.reason


def _band(path, xres):
    driver = gdal.GetDriverByName("GTiff")
    size = int(100 / xres)
    ds = driver.Create(str(path), size, size, 1, gdal.GDT_UInt16)
    ds.SetGeoTransform([500000, xres, 0, 7400000, 0, -xres])
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(32723)
    ds.SetProjection(srs.ExportToWkt())
    ds.GetRasterBand(1).WriteArray(np.full((size, size), 1000, dtype=np.uint16))
    ds = None
    return str(path)


def test_build_vrt(tmp_path):
    paths = [
        _band(tmp_path / f"{c}.tif", r) for c, r in (("r", 10), ("g", 10), ("b", 20))
    ]
    out = build_vrt(paths, str(tmp_path / "rgb.vrt"))
    ds = gdal.Open(out)
    assert ds.RasterCount == 3
    assert ds.GetGeoTransform()[1] == 10
