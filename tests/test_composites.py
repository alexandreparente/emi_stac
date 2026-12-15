# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-2.0-or-later

from emi_stac.core.composites import available_products, band_assets, product_assets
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
    ]
    assert [p.key for p in indices] == ["ndvi", "ndwi", "ndmi", "nbr", "ndbi"]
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
