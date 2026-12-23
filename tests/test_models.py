# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import pytest

from emi_stac.models.asset import LayerKind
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


def test_thumbnail_falls_back_to_small_geotiff(load_fixture):
    item = Item.from_dict(load_fixture("item_planetary_computer_s2_pvi.json"))
    assert item.thumbnail.key == "preview"
    assert item.preview.key == "preview"


def test_large_geotiff_is_never_a_thumbnail():
    big = {
        "href": "https://example.com/visual.tif",
        "type": "image/tiff; application=geotiff",
        "roles": ["overview"],
        "proj:shape": [10980, 10980],
    }
    unsized = {**big, "href": "https://example.com/other.tif"}
    del unsized["proj:shape"]
    item = Item.from_dict({"id": "x", "assets": {"visual": big, "other": unsized}})
    assert item.thumbnail is None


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
    assert [b.common_name for b in item.assets["B04_10m"].bands] == ["red"]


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
    assert [b.common_name for b in red.bands] == ["red"]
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


STORAGE_EXT = "https://stac-extensions.github.io/storage/v2.0.0/schema.json"


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        # Planetary Computer sentinel-2-l2a
        (
            {
                "id": "s2",
                "stac_extensions": [STORAGE_EXT],
                "summaries": {"eo:bands": [{"name": "B04"}], "gsd": [10]},
            },
            True,
        ),
        # Planetary Computer cop-dem-glo-30
        (
            {
                "id": "dem",
                "stac_extensions": [STORAGE_EXT],
                "summaries": {"gsd": [30], "platform": ["TanDEM-X"]},
            },
            False,
        ),
        (
            {
                "id": "assets",
                "stac_extensions": [STORAGE_EXT],
                "item_assets": {"B04": {"eo:bands": [{"name": "B04"}]}},
            },
            True,
        ),
    ],
)
def test_has_eo_without_eo_extension(data, expected):
    assert Collection.from_dict(data).has_eo is expected


def test_tolerates_missing_fields():
    item = Item.from_dict({"id": "only-id"})
    assert item.thumbnail is None
    assert item.acquired is None
    assert item.assets == {}


def test_file_names_of_addresses_without_one():
    odata = "https://example.org/odata/v1/Assets({})/$value"
    item = Item.from_dict(
        {
            "id": "S2",
            "assets": {
                "Product": {
                    "href": odata.format(1),
                    "type": "application/zip",
                    "file:local_path": "S2.SAFE.zip",
                },
                "thumbnail": {"href": odata.format(2), "type": "image/jpeg"},
                "other": {"href": "https://example.org/"},
                "B04": {"href": "s3://eodata/x/B04_10m.jp2", "type": "image/jp2"},
            },
        }
    )
    names = {key: asset.file_name for key, asset in item.assets.items()}
    assert names == {
        "Product": "S2.SAFE.zip",
        "thumbnail": "thumbnail.jpg",
        "other": "other",
        "B04": "B04_10m.jp2",
    }
