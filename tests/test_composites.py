# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from dataclasses import replace

import numpy as np
from osgeo import gdal, osr

from emi_stac.core import recipes
from emi_stac.core.composites import (
    available_products,
    band_assets,
    build_index_vrt,
    product_assets,
    supports_expression,
)
from emi_stac.core.formula import muparser_expression
from emi_stac.models.item import Item
from emi_stac.ui.result_delegate import platform_label


def _item_with_bands():
    names = {
        "B02": "blue",
        "B03": "green",
        "B04": "red",
        "B08": "nir",
        "B11": "swir16",
        "B12": "swir22",
    }
    cog = "image/tiff; application=geotiff; profile=cloud-optimized"
    return Item.from_dict(
        {
            "id": "x",
            "collection": "sentinel-2-l2a",
            "properties": {"s2:mgrs_tile": "23KLP"},
            "assets": {
                key: {
                    "href": f"https://e/{key}.tif",
                    "type": cog,
                    "eo:bands": [{"common_name": cn}],
                }
                for key, cn in names.items()
            },
        }
    )


def test_products_from_common_names():
    compositions, indices = available_products(_item_with_bands())
    assert [p.key for p in compositions] == [
        "natural_color",
        "false_color",
        "swir",
        "agriculture",
        "swir_red",
    ]
    assert [p.key for p in indices] == [
        "ndvi",
        "ndwi",
        "ndmi",
        "nbr",
        "nbr2",
        "mirbi",
        "ndbi",
    ]
    ndvi = next(p for p in indices if p.key == "ndvi")
    assert [a.key for a in product_assets(_item_with_bands(), ndvi)] == ["B08", "B04"]


def test_rules_feed_natural_color(load_fixture):
    item = Item.from_dict(load_fixture("item_bdc_cbers.json"))
    assert {"red", "green", "blue"} <= set(band_assets(item))
    compositions, indices = available_products(item)
    assert [p.key for p in compositions] == ["natural_color"]
    assert indices == []


def test_tile_labels():
    assert _item_with_bands().tile == "23KLP"
    item = Item.from_dict(
        {"id": "l", "properties": {"landsat:wrs_path": "219", "landsat:wrs_row": "076"}}
    )
    assert item.tile == "219/076"
    mgrs = {"mgrs:utm_zone": 23, "mgrs:latitude_band": "K", "mgrs:grid_square": "LP"}
    assert Item.from_dict({"id": "m", "properties": mgrs}).tile == "23KLP"
    assert Item.from_dict({"id": "n"}).tile == ""


def test_platform_label():
    assert platform_label("sentinel-2b") == "Sentinel-2B"
    assert platform_label("landsat-9") == "Landsat-9"
    assert platform_label("CBERS-4A") == "CBERS-4A"


def _band(path, size, res, value):
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(32723)
    dataset = gdal.GetDriverByName("GTiff").Create(
        str(path), size, size, 1, gdal.GDT_UInt16
    )
    dataset.SetGeoTransform((500000, res, 0, 7000000, 0, -res))
    dataset.SetProjection(srs.ExportToWkt())
    band = dataset.GetRasterBand(1)
    band.SetNoDataValue(0)
    band.WriteArray(np.full((size, size), value, np.uint16))
    dataset.BuildOverviews("AVERAGE", [2, 4])
    dataset = None
    return str(path)


def test_index_of_mixed_resolutions_covers_the_whole_scene(tmp_path):
    nir = _band(tmp_path / "nir.tif", 200, 10, 4000)
    swir = _band(tmp_path / "swir.tif", 100, 20, 2000)
    output = build_index_vrt(
        [nir, swir], str(tmp_path / "nbr.vrt"), [(0.0001, -0.1), (0.0001, -0.1)]
    )
    dataset = gdal.Open(output)
    values = dataset.GetRasterBand(1).ReadAsArray()
    assert values.shape == (200, 200)
    assert not np.isnan(values).any()
    # reflectances 0.3 and 0.1 after scale and offset
    assert np.allclose(values, 0.5)
    assert dataset.GetRasterBand(1).GetOverviewCount() > 0


def test_index_tooltip_shows_name_and_formula():

    ndvi = recipes.builtin(recipes.INDEX, "ndvi")
    assert ndvi.tooltip() == (
        "Normalized Difference Vegetation Index\nNDVI = (NIR \u2212 Red) / (NIR + Red)"
    )
    nbr = recipes.builtin(recipes.INDEX, "nbr")
    assert nbr.tooltip().endswith("NBR = (NIR \u2212 SWIR2) / (NIR + SWIR2)")


def test_recipes_keep_order_visibility_and_edits():

    indices = recipes.load(recipes.INDEX)
    ndvi = next(r for r in indices if r.key == "ndvi")
    edited = replace(ndvi, minimum=0.0, visible=True)
    own = recipes.Recipe(
        recipes.new_key(), recipes.INDEX, "Mine", formula="(B08 - B04) / (B08 + B04)"
    )
    others = [replace(r, visible=False) for r in indices if r.key != "ndvi"]
    recipes.save(recipes.INDEX, [own, edited, *others])
    loaded = recipes.load(recipes.INDEX)
    assert [r.key for r in loaded[:2]] == [own.key, "ndvi"]
    assert loaded[1].minimum == 0.0
    assert recipes.is_modified(loaded[1])
    assert [r.key for r in recipes.visible(recipes.INDEX)] == [own.key, "ndvi"]
    # bands found by asset key when the formula does not use common names
    _compositions, available = available_products(_item_with_bands())
    assert [r.key for r in available] == [own.key, "ndvi"]
    assert [a.key for a in product_assets(_item_with_bands(), own)] == ["B08", "B04"]
    recipes.reset(recipes.INDEX)
    assert not recipes.is_modified(recipes.load(recipes.INDEX)[0])


def test_free_formula_with_expression_or_raster_calculator(tmp_path):

    swir22 = _band(tmp_path / "swir22.tif", 100, 20, 2000)
    swir16 = _band(tmp_path / "swir16.tif", 100, 20, 3000)
    mirbi = recipes.builtin(recipes.INDEX, "mirbi")
    paths = [swir22, swir16]
    scaling = [(0.0001, 0.0), (0.0001, 0.0)]
    expected = 10 * 0.2 - 9.8 * 0.3 + 2
    for expression, name in ((True, "expr.vrt"), (False, "calc.vrt")):
        if expression and not supports_expression():
            continue
        output = build_index_vrt(
            paths,
            str(tmp_path / name),
            scaling,
            mirbi.formula,
            list(mirbi.band_names),
            expression=expression,
        )
        assert output.endswith(".vrt" if expression else ".tif")
        dataset = gdal.Open(output)
        values = dataset.GetRasterBand(1).ReadAsArray()
        assert np.allclose(values, expected, atol=1e-4)


def test_muparser_translation():

    assert muparser_expression("nir > 0.2 AND red = 1 or red <= 2") == (
        "nir > 0.2 && red == 1 || red <= 2"
    )
