# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import pytest

from emi_stac.models.asset import AssetGroup, LayerKind
from emi_stac.models.collection import Collection
from emi_stac.models.item import Item


@pytest.mark.parametrize(
    ("fixture", "key"),
    [
        ("item_earth_search_s2.json", "thumbnail"),
        ("item_planetary_computer_landsat.json", "rendered_preview"),
        ("item_copernicus_s2.json", "thumbnail"),
        ("item_bdc_cbers.json", "thumbnail"),
    ],
)
def test_thumbnail_per_provider(load_fixture, fixture, key):
    item = Item.from_dict(load_fixture(fixture))
    assert item.thumbnail is not None
    assert item.thumbnail.key == key


def test_preview_prefers_overview(load_fixture):
    item = Item.from_dict(load_fixture("item_planetary_computer_landsat.json"))
    assert item.preview.key == "rendered_preview"


def test_item_properties(load_fixture):
    item = Item.from_dict(load_fixture("item_earth_search_s2.json"))
    assert item.uid == "sentinel-2-l2a/S2B_23KLP_20261201_0_L2A"
    assert item.cloud_cover == 12.5
    assert item.platform == "sentinel-2b"
    assert item.acquired.year == 2026
    assert item.acquired.tzinfo is not None
    assert item.self_href.endswith("S2B_23KLP_20261201_0_L2A")


def test_item_without_cloud_cover(load_fixture):
    item = Item.from_dict(load_fixture("item_bdc_cbers.json"))
    assert item.cloud_cover is None


def test_asset_classification(load_fixture):
    assets = Item.from_dict(load_fixture("item_earth_search_s2.json")).assets
    assert assets["red"].layer_kind == LayerKind.RASTER
    assert assets["red"].is_cloud_optimized
    assert assets["red"].size == 200000000
    assert assets["red"].gsd == 10
    assert assets["red"].group == AssetGroup.DATA
    assert assets["visual"].group == AssetGroup.VISUAL
    assert assets["granule_metadata"].group == AssetGroup.METADATA
    assert assets["thumbnail"].group == AssetGroup.PREVIEW
    assert not assets["scl_zarr"].is_downloadable
    assert assets["red"].is_downloadable


def test_alternate_and_s3_hrefs(load_fixture):
    assets = Item.from_dict(load_fixture("item_earth_search_s2.json")).assets
    assert assets["granule_metadata"].http_href().startswith("https://")
    item = Item.from_dict(load_fixture("item_copernicus_s2.json"))
    assert item.assets["B04_10m"].http_href().startswith("https://zipper.")
    assert item.assets["B03_10m"].http_href() == (
        "https://eodata.s3.amazonaws.com/Sentinel-2/MSI/L2A/x/B03_10m.jp2"
    )


def test_stac_11_bands(load_fixture):
    item = Item.from_dict(load_fixture("item_copernicus_s2.json"))
    assert item.assets["B04_10m"].common_names == ["red"]


def test_item_assets_defaults(load_fixture):
    page = load_fixture("collections_page1.json")
    collection = Collection.from_dict(page["collections"][0])
    data = {
        "id": "x",
        "collection": collection.id,
        "assets": {"red": {"href": "a.tif"}},
    }
    item = Item.from_dict(data, collection.item_assets)
    red = item.assets["red"]
    assert red.common_names == ["red"]
    assert red.href == "a.tif"
    assert red.gsd == 10


def test_collection(load_fixture):
    page = load_fixture("collections_page1.json")
    s2 = Collection.from_dict(page["collections"][0])
    dem = Collection.from_dict(page["collections"][1])
    assert s2.has_eo is True
    assert dem.has_eo is None
    assert s2.url.endswith("sentinel-2-l2a")
    assert s2.interval[1] is None


def test_tolerates_missing_fields():
    item = Item.from_dict({"id": "only-id"})
    assert item.thumbnail is None
    assert item.acquired is None
    assert item.assets == {}
