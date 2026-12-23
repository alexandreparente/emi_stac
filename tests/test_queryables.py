# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from emi_stac.core import queryables
from emi_stac.core.capabilities import parse_capabilities
from emi_stac.core.queryables import (
    BOOLEAN,
    INTEGER,
    NUMBER,
    STRING,
    condition_from_dict,
    condition_to_dict,
    cql2_json,
    cql2_text,
    fetch_queryables,
    matches,
    parse_queryables,
    query_extension,
    queryables_url,
)
from emi_stac.core.search_service import (
    apply_client_filter,
    build_search,
    build_static_browse,
)
from emi_stac.core.session import StacSession
from emi_stac.models.catalog import CloudFilterMode, ItemPage
from emi_stac.models.collection import Collection
from emi_stac.models.item import Item
from emi_stac.models.search_params import Condition, SearchParams
from emi_stac.tasks.base_task import TaskRegistry
from emi_stac.utils.authentication import ConnectionAuth
from emi_stac.utils.network import StacError

SCHEMA = {
    "properties": {
        "id": {"type": "string", "title": "Item ID"},
        "datetime": {"type": "string", "format": "date-time"},
        "geometry": {"$ref": "https://geojson.org/schema/Feature.json"},
        "eo:cloud_cover": {"type": "number", "minimum": 0, "maximum": 100},
        "published": {"type": "string", "format": "date-time", "title": "Pub"},
        "platform": {
            "enum": ["sentinel-2a", "sentinel-2b"],
            "type": "string",
            "title": "Platform",
        },
        "s2:mgrs_tile": {"type": "string", "title": "MGRS Tile"},
        "sat:relative_orbit": {
            "$ref": "https://stac-extensions.github.io/sat/v1.0.0/schema.json#x",
            "title": "Relative Orbit",
        },
        "s2:water_percentage": {
            "type": "number",
            "title": "Water Pct.",
            "minimum": 0,
            "maximum": 100,
        },
        "proj:epsg": {"type": ["integer", "null"], "title": "EPSG code"},
        "instruments": {"type": "array"},
        "unknown:ref": {"$ref": "https://example.org/schema.json#x"},
        "landsat:flag": {"type": "boolean"},
    }
}


def test_parse_queryables_keeps_plain_fields():
    found = {q.name: q for q in parse_queryables(SCHEMA)}
    assert set(found) == {
        "platform",
        "s2:mgrs_tile",
        "sat:relative_orbit",
        "s2:water_percentage",
        "proj:epsg",
        "landsat:flag",
    }
    assert found["platform"].kind == STRING
    assert found["platform"].choices == ("sentinel-2a", "sentinel-2b")
    assert found["platform"].operators == ("=", "<>")
    assert found["sat:relative_orbit"].kind == INTEGER
    assert found["proj:epsg"].kind == INTEGER
    assert found["s2:water_percentage"].kind == NUMBER
    assert found["s2:water_percentage"].maximum == 100
    assert len(found["s2:water_percentage"].operators) == 6
    assert found["landsat:flag"].kind == BOOLEAN
    assert found["landsat:flag"].choices == (True, False)
    titles = [q.title for q in parse_queryables(SCHEMA)]
    assert titles == sorted(titles, key=str.lower)


def test_queryables_url():
    collection = Collection.from_dict(
        {"id": "c", "links": [{"rel": "self", "href": "https://x.org/c/"}]}
    )
    assert queryables_url(collection) == "https://x.org/c/queryables"
    linked = Collection.from_dict(
        {
            "id": "c",
            "links": [
                {"rel": "self", "href": "https://x.org/c"},
                {
                    "rel": "http://www.opengis.net/def/rel/ogc/1.0/queryables",
                    "href": "https://x.org/q",
                },
            ],
        }
    )
    assert queryables_url(linked) == "https://x.org/q"


CONDITIONS = [
    Condition("sat:orbit_state", "=", "descending"),
    Condition("sat:relative_orbit", "<=", 100),
    Condition("s2:mgrs_tile", "<>", "25M'BN"),
]


@pytest.mark.parametrize("status", [404, 503, None])
def test_only_unsupported_queryables_count_as_empty(monkeypatch, status):
    def fail(*_args, **_kwargs):
        message = "failed"
        raise StacError(message, status)

    monkeypatch.setattr(queryables, "request_json", fail)
    url = "https://example.org/queryables"
    if status == 404:
        assert fetch_queryables(url, ConnectionAuth()) == []
    else:
        with pytest.raises(StacError):
            fetch_queryables(url, ConnectionAuth())


def test_failed_queryables_are_read_again():
    session = StacSession(TaskRegistry())
    url = "https://example.org"
    session.connection = SimpleNamespace(url=url)
    loaded = []
    session.queryables_loaded.connect(lambda _cid, found: loaded.append(found))
    task = SimpleNamespace(
        was_canceled=False, error="failed", result=None, collection_id="s2"
    )
    session._on_queryables_done(task, (url, "s2"))
    assert loaded == [[]]
    assert session.queryables("s2") is None
    task.error, task.result = "", []
    session._on_queryables_done(task, (url, "s2"))
    assert session.queryables("s2") == []


def test_encodings():
    assert cql2_text(CONDITIONS) == (
        "sat:orbit_state = 'descending' AND sat:relative_orbit <= 100 "
        "AND s2:mgrs_tile <> '25M''BN'"
    )
    assert cql2_text([Condition("a", "=", True), Condition("b", ">", 1.5)]) == (
        "a = TRUE AND b > 1.5"
    )
    assert cql2_json(CONDITIONS[:1]) == {
        "op": "=",
        "args": [{"property": "sat:orbit_state"}, "descending"],
    }
    assert cql2_json(CONDITIONS)["op"] == "and"
    assert len(cql2_json(CONDITIONS)["args"]) == 3
    assert query_extension(CONDITIONS) == {
        "sat:orbit_state": {"eq": "descending"},
        "sat:relative_orbit": {"lte": 100},
        "s2:mgrs_tile": {"neq": "25M'BN"},
    }


def test_condition_dicts_and_local_match():
    for condition in CONDITIONS:
        assert condition_from_dict(condition_to_dict(condition)) == condition
    assert condition_from_dict({"name": "a", "op": "like", "value": 1}) is None
    assert condition_from_dict({"name": "a"}) is None
    props = {"sat:relative_orbit": 52, "sat:orbit_state": "ascending"}
    assert matches(props, CONDITIONS[1])
    assert not matches(props, CONDITIONS[0])
    assert matches(props, CONDITIONS[2])  # missing property: kept
    assert matches({"sat:relative_orbit": "x"}, CONDITIONS[1])  # not comparable


def _caps(load_fixture, name):
    return parse_capabilities("https://example.org/v1", load_fixture(name))


def test_filters_join_the_cloud_limit(load_fixture):
    params = SearchParams(collections=["c"], max_cloud=20, filters=CONDITIONS[:2])
    caps = _caps(load_fixture, "earth_search_landing.json")
    plan = build_search(params, caps)
    query = parse_qs(urlsplit(plan.request.url).query)
    assert query["filter"] == [
        "eo:cloud_cover <= 20 AND sat:orbit_state = 'descending' "
        "AND sat:relative_orbit <= 100"
    ]
    assert not plan.client_filter.active

    caps.filter_cql2_text = False
    caps.filter_cql2_json = True
    caps.search_post = True
    body = build_search(params, caps).request.body
    assert body["filter-lang"] == "cql2-json"
    assert [a["args"][0]["property"] for a in body["filter"]["args"]] == [
        "eo:cloud_cover",
        "sat:orbit_state",
        "sat:relative_orbit",
    ]

    only_filters = SearchParams(filters=CONDITIONS[:1])
    caps.filter_cql2_json = False
    caps.query = True
    body = build_search(only_filters, caps).request.body
    assert body["query"] == {"sat:orbit_state": {"eq": "descending"}}


def _item(uid, **props):
    return Item.from_dict({"id": uid, "collection": "c", "properties": props})


def test_filters_are_applied_locally_without_server_support(load_fixture):
    caps = _caps(load_fixture, "bdc_landing.json")
    caps.filter_cql2_text = caps.filter_cql2_json = caps.query = False
    caps.search_post = False
    plan = build_search(SearchParams(filters=CONDITIONS[:1]), caps)
    assert plan.cloud_mode == CloudFilterMode.CLIENT
    assert "filter" not in plan.request.url
    page = ItemPage(
        [
            _item("a", **{"sat:orbit_state": "descending"}),
            _item("b", **{"sat:orbit_state": "ascending"}),
            _item("c"),
        ]
    )
    kept = apply_client_filter(page, plan.client_filter)
    assert [it.id for it in kept.items] == ["a", "c"]
    static = build_static_browse(SearchParams(filters=CONDITIONS[:1]), "https://x/c")
    assert static.client_filter.conditions == CONDITIONS[:1]
