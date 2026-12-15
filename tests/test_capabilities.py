# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-2.0-or-later

from emi_stac.core.capabilities import parse_capabilities
from emi_stac.models.catalog import CloudFilterMode


def test_earth_search(load_fixture):
    url = "https://earth-search.aws.element84.com/v1"
    caps = parse_capabilities(url, load_fixture("earth_search_landing.json"))
    assert caps.is_api
    assert caps.can_search
    assert caps.search_get
    assert caps.search_post
    assert caps.filter_cql2_text
    assert caps.filter_cql2_json
    assert caps.query
    assert caps.collections_url == url + "/collections"
    assert caps.cloud_filter_mode() == CloudFilterMode.CQL2_TEXT


def test_relative_links(load_fixture):
    caps = parse_capabilities(
        "https://data.inpe.br/bdc/stac/v1/", load_fixture("bdc_landing.json")
    )
    assert caps.search_url == "https://data.inpe.br/bdc/stac/v1/search"
    assert caps.collections_url == "https://data.inpe.br/bdc/stac/v1/collections"
    assert not caps.filter_cql2_text
    assert caps.cloud_filter_mode() == CloudFilterMode.CLIENT


def test_conformance_endpoint_merge(load_fixture):
    landing = load_fixture("bdc_landing.json")
    landing.pop("conformsTo")
    caps = parse_capabilities(
        "https://data.inpe.br/bdc/stac/v1/",
        landing,
        ["https://api.stacspec.org/v1.0.0/item-search#query"],
    )
    assert caps.query
    assert caps.cloud_filter_mode() == CloudFilterMode.QUERY


def test_static_catalog(load_fixture):
    caps = parse_capabilities(
        "https://example.org/catalog.json", load_fixture("static_catalog.json")
    )
    assert not caps.is_api
    assert not caps.can_search
    assert caps.collections_url == ""
