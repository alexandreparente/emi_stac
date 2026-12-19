# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

from emi_stac.core.capabilities import parse_capabilities
from emi_stac.core.search_service import (
    STATIC,
    ClientFilter,
    apply_client_filter,
    build_search,
    build_static_browse,
    next_request,
    parse_item_page,
    sort_items,
)
from emi_stac.models.catalog import CloudFilterMode, ItemPage
from emi_stac.models.item import Item
from emi_stac.models.search_params import SearchParams, SortOrder

POLYGON = {
    "type": "Polygon",
    "coordinates": [[[-46, -24], [-45, -24], [-45, -23], [-46, -23], [-46, -24]]],
}


def _caps(load_fixture, name="earth_search_landing.json"):
    return parse_capabilities("https://example.org/v1", load_fixture(name))


def test_get_with_cql2_text(load_fixture):
    params = SearchParams(
        collections=["sentinel-2-l2a"],
        bbox=[-46.0, -24.0, -45.0, -23.0],
        start=datetime(2026, 1, 1, tzinfo=timezone.utc),
        end=datetime(2026, 1, 31, 23, 59, 59, tzinfo=timezone.utc),
        max_cloud=20,
        limit=10,
    )
    plan = build_search(params, _caps(load_fixture))
    assert plan.request.method == "GET"
    query = parse_qs(urlsplit(plan.request.url).query)
    assert query["collections"] == ["sentinel-2-l2a"]
    assert query["bbox"] == ["-46,-24,-45,-23"]
    assert query["datetime"] == ["2026-01-01T00:00:00Z/2026-01-31T23:59:59Z"]
    assert query["filter"] == ["eo:cloud_cover <= 20"]
    assert query["filter-lang"] == ["cql2-text"]
    assert query["limit"] == ["10"]
    assert not plan.client_filter.active


def test_intersects_uses_post_and_cql2_json(load_fixture):
    params = SearchParams(intersects=POLYGON, max_cloud=30)
    plan = build_search(params, _caps(load_fixture))
    assert plan.request.method == "POST"
    assert plan.request.body["intersects"] == POLYGON
    assert plan.request.body["filter-lang"] == "cql2-json"
    assert plan.request.body["filter"]["args"][1] == 30


def test_client_fallback_without_post_or_filter(load_fixture):
    caps = _caps(load_fixture, "bdc_landing.json")
    caps.search_post = False
    plan = build_search(SearchParams(intersects=POLYGON, max_cloud=10), caps)
    assert plan.request.method == "GET"
    assert "bbox=-46,-24,-45,-23" in plan.request.url
    assert plan.cloud_mode == CloudFilterMode.CLIENT
    assert plan.client_filter.max_cloud == 10
    assert plan.client_filter.intersects == POLYGON


def test_query_extension(load_fixture):
    caps = _caps(load_fixture, "bdc_landing.json")
    caps.query = True
    plan = build_search(SearchParams(max_cloud=5), caps)
    assert plan.request.method == "POST"
    assert plan.request.body["query"] == {"eo:cloud_cover": {"lte": 5}}


def test_open_intervals():
    start = datetime(2026, 5, 1, tzinfo=timezone.utc)
    assert SearchParams(start=start).datetime_range() == "2026-05-01T00:00:00Z/.."
    assert SearchParams(end=start).datetime_range() == "../2026-05-01T00:00:00Z"
    assert SearchParams().datetime_range() is None


def test_page_and_next_post_merge(load_fixture):
    page = parse_item_page(load_fixture("search_page.json"))
    assert len(page.items) == 2
    assert page.number_matched == 128
    assert page.next_link.method == "POST"
    previous = build_search(
        SearchParams(intersects=POLYGON), _caps(load_fixture)
    ).request
    following = next_request(page.next_link, previous)
    assert following.body["next"] == "token123"
    assert following.body["intersects"] == POLYGON


def test_client_filter_keeps_unknown_cloud(load_fixture):
    data = load_fixture("search_page.json")
    data["features"].append(load_fixture("item_bdc_cbers.json"))
    page = parse_item_page(data)
    filtered = apply_client_filter(page, ClientFilter(max_cloud=20))
    ids = [item.id for item in filtered.items]
    assert "S2B_23KLP_20261201_0_L2A" in ids
    assert "CB4A-WFI-L4-SR-1_V2_20261128_215_132" in ids
    assert "LC09_L2SP_219076_20261130_02_T1" not in ids
    assert filtered.client_filtered == 1


def test_client_filter_geometry(load_fixture):
    page = parse_item_page(load_fixture("search_page.json"))
    far = {
        "type": "Polygon",
        "coordinates": [[[10, 10], [11, 10], [11, 11], [10, 11], [10, 10]]],
    }
    assert apply_client_filter(page, ClientFilter(intersects=far)).items == []


def test_static_browse_plan():
    plan = build_static_browse(
        SearchParams(bbox=[-46, -24, -45, -23], limit=5),
        "https://example.org/coll/collection.json",
    )
    assert plan.request.method == STATIC
    assert plan.request.body == {"offset": 0, "limit": 5}
    assert plan.client_filter.intersects is not None


def test_sortby_get_and_post(load_fixture):
    caps = _caps(load_fixture)
    assert caps.sort
    params = SearchParams(collections=["c"], sort=SortOrder.NEWEST)
    plan = build_search(params, caps)
    assert plan.request.method == "GET"
    query = parse_qs(urlsplit(plan.request.url).query)
    assert query["sortby"] == ["-properties.datetime"]
    assert plan.local_sort is None

    params = SearchParams(intersects=POLYGON, sort=SortOrder.LEAST_CLOUDY)
    plan = build_search(params, caps)
    assert plan.request.method == "POST"
    assert plan.request.body["sortby"] == [
        {"field": "properties.eo:cloud_cover", "direction": "asc"}
    ]
    oldest = SearchParams(sort=SortOrder.OLDEST)
    assert "sortby=%2Bproperties.datetime" in build_search(oldest, caps).request.url


def test_local_sort_without_the_extension(load_fixture):
    caps = _caps(load_fixture, "bdc_landing.json")
    caps.sort = False
    plan = build_search(SearchParams(sort=SortOrder.OLDEST), caps)
    assert "sortby" not in plan.request.url
    assert plan.local_sort == SortOrder.OLDEST
    static = build_static_browse(SearchParams(sort=SortOrder.NEWEST), "https://x/c")
    assert static.local_sort == SortOrder.NEWEST


def _item(uid, day=None, cloud=None):
    props = {"datetime": f"2026-01-{day:02d}T10:00:00Z" if day else None}
    if cloud is not None:
        props["eo:cloud_cover"] = cloud
    return Item.from_dict({"id": uid, "collection": "c", "properties": props})


def test_sort_items_puts_unknown_last():
    items = [_item("a", 3, 50), _item("b", None, None), _item("c", 1, 5), _item("d", 9)]
    ids = lambda found: [it.id for it in found]  # noqa: E731
    assert ids(sort_items(items, SortOrder.NEWEST)) == ["d", "a", "c", "b"]
    assert ids(sort_items(items, SortOrder.OLDEST)) == ["c", "a", "d", "b"]
    assert ids(sort_items(items, SortOrder.LEAST_CLOUDY)) == ["c", "a", "b", "d"]


def test_search_by_ids(load_fixture):
    caps = _caps(load_fixture)
    params = SearchParams(collections=["c"], ids=["a", "b"])
    plan = build_search(params, caps)
    assert plan.request.method == "GET"
    query = parse_qs(urlsplit(plan.request.url).query)
    assert query["ids"] == ["a,b"]
    assert "bbox" not in query
    assert "datetime" not in query

    caps.search_get = False
    plan = build_search(params, caps)
    assert plan.request.body["ids"] == ["a", "b"]

    # Static catalogs keep only the typed ids.
    static = build_static_browse(SearchParams(ids=["c"]), "https://x/c")
    page = ItemPage([_item("a", 1), _item("c", 2)])
    assert [it.id for it in apply_client_filter(page, static.client_filter).items] == [
        "c"
    ]


def test_search_by_part_of_the_id(load_fixture):
    from emi_stac.models.search_params import like_matches

    caps = _caps(load_fixture, "bdc_landing.json")
    caps.filter_cql2_text, caps.search_get = True, True
    assert caps.id_like
    params = SearchParams(collections=["c"], id_text="T23_KLP", max_cloud=10)
    plan = build_search(params, caps)
    query = parse_qs(urlsplit(plan.request.url).query)
    assert query["filter"] == ["id like '%T23_KLP%'"]
    assert plan.client_filter.id_pattern == "%T23_KLP%"

    caps.filter_cql2_text = False
    caps.filter_cql2_json, caps.search_post = True, True
    body = build_search(params, caps).request.body
    assert body["filter"] == {
        "op": "like",
        "args": [{"property": "id"}, "%T23_KLP%"],
    }

    caps.filter_cql2_json, caps.query = False, True
    assert not caps.id_like
    plan = build_search(params, caps)
    assert plan.cloud_mode == CloudFilterMode.CLIENT

    page = ItemPage([_item("S2_T23_KLP_1", 1), _item("S2_T20MNV", 2)])
    kept = apply_client_filter(page, plan.client_filter).items
    assert [it.id for it in kept] == ["S2_T23_KLP_1"]
    assert like_matches("aXb", "a_b")
    assert not like_matches("a.b.c", "%x%")
