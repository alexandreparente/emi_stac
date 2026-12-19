# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Detects STAC API capabilities from the landing page and /conformance."""

import re
from urllib.parse import urljoin

from qgis.core import QgsFeedback
from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.models.catalog import Capabilities
from emi_stac.models.link import parse_links
from emi_stac.utils.authentication import ConnectionAuth
from emi_stac.utils.network import StacError, request_json

_ITEM_SEARCH = re.compile(r"api\.stacspec\.org/v1\.[^/]*/item-search$")
_CORE = re.compile(r"api\.stacspec\.org/v1\.[^/]*/core$")
_FILTER = re.compile(r"api\.stacspec\.org/v1\.[^/]*/item-search#filter$")
_QUERY = re.compile(r"api\.stacspec\.org/v1\.[^/]*/item-search#query$")
_SORT = re.compile(r"api\.stacspec\.org/v1\.[^/]*/item-search#sort$")
_CQL2_TEXT = re.compile(r"opengis\.net/spec/cql2/1\.0/conf/cql2-text$")
_CQL2_JSON = re.compile(r"opengis\.net/spec/cql2/1\.0/conf/cql2-json$")
_FILTER_GENERIC = re.compile(r"/filter$|#filter$")


def _matches(pattern: re.Pattern, classes: list[str]) -> bool:
    return any(pattern.search(c) for c in classes)


def parse_capabilities(
    root_url: str, landing: dict, conformance: list[str] | None = None
) -> Capabilities:
    classes = list(landing.get("conformsTo") or []) + list(conformance or [])
    classes = sorted(set(classes))
    links = parse_links(landing.get("links"), root_url)
    search_links = [lk for lk in links if lk.rel == "search"]
    data_link = next((lk for lk in links if lk.rel == "data"), None)

    item_search = _matches(_ITEM_SEARCH, classes)
    is_api = item_search or _matches(_CORE, classes) or bool(search_links)
    methods = {lk.method for lk in search_links}
    search_url = search_links[0].href if search_links else ""
    if item_search and not search_url:
        search_url = urljoin(root_url.rstrip("/") + "/", "search")
    # STAC API requires GET; POST is optional and advertised by link method.
    search_get = bool(search_url) and (not methods or "GET" in methods)
    search_post = "POST" in methods

    has_filter = _matches(_FILTER, classes) or _matches(_FILTER_GENERIC, classes)
    cql2_text = has_filter and (
        _matches(_CQL2_TEXT, classes) or not _matches(_CQL2_JSON, classes)
    )
    cql2_json = has_filter and _matches(_CQL2_JSON, classes)

    collections_url = data_link.href if data_link else ""
    if is_api and not collections_url:
        collections_url = urljoin(root_url.rstrip("/") + "/", "collections")

    return Capabilities(
        root_url=root_url,
        title=str(landing.get("title") or landing.get("id") or ""),
        is_api=is_api,
        search_url=search_url,
        search_get=search_get,
        search_post=search_post,
        collections_url=collections_url,
        filter_cql2_text=cql2_text,
        filter_cql2_json=cql2_json,
        query=_matches(_QUERY, classes),
        sort=_matches(_SORT, classes),
        conformance=classes,
    )


def detect_capabilities(
    root_url: str, auth: ConnectionAuth, feedback: QgsFeedback | None = None
) -> Capabilities:
    landing = request_json(root_url, auth, feedback=feedback)
    if not isinstance(landing, dict):
        message = QCoreApplication.translate("EmiSTAC", "Invalid STAC landing page.")
        raise StacError(message)
    conformance: list[str] = []
    if not landing.get("conformsTo"):
        conformance_link = next(
            (
                lk
                for lk in parse_links(landing.get("links"), root_url)
                if lk.rel == "conformance"
            ),
            None,
        )
        url = (
            conformance_link.href
            if conformance_link
            else urljoin(root_url.rstrip("/") + "/", "conformance")
        )
        try:
            data = request_json(url, auth, feedback=feedback)
            conformance = list((data or {}).get("conformsTo") or [])
        except StacError:
            conformance = []
    return parse_capabilities(root_url, landing, conformance)
