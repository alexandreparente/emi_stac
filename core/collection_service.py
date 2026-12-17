# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import time

from qgis.core import QgsFeedback
from qgis.PyQt.QtCore import QUrl, QUrlQuery

from emi_stac.models.catalog import Capabilities
from emi_stac.models.collection import Collection
from emi_stac.models.link import find_link, parse_links
from emi_stac.utils.authentication import ConnectionAuth
from emi_stac.utils.network import CanceledError, StacError, request_json

MAX_PAGES = 50
PAGE_LIMIT = 100
# pause between pages, so rate limited catalogs are not hit in a burst
PAGE_PAUSE_S = 0.2
HTTP_BAD_REQUEST = 400


def with_limit(url: str, limit: int = PAGE_LIMIT) -> str:
    qurl = QUrl(url)
    query = QUrlQuery(qurl)
    if query.hasQueryItem("limit"):
        return url
    query.addQueryItem("limit", str(limit))
    qurl.setQuery(query)
    return qurl.toString()


def parse_collections(data: dict, base_url: str = "") -> list[Collection]:
    return [
        Collection.from_dict(c, base_url)
        for c in data.get("collections") or []
        if isinstance(c, dict) and c.get("id")
    ]


def _child_collections(
    landing_url: str, auth: ConnectionAuth, feedback: QgsFeedback | None
) -> list[Collection]:
    """Static catalogs: follow child links of the root catalog."""
    landing = request_json(landing_url, auth, feedback=feedback)
    result = []
    for link in parse_links(landing.get("links"), landing_url):
        if link.rel != "child":
            continue
        if feedback is not None and feedback.isCanceled():
            raise CanceledError
        try:
            data = request_json(link.href, auth, feedback=feedback)
        except StacError:
            continue
        if isinstance(data, dict) and data.get("type") == "Collection":
            result.append(Collection.from_dict(data, link.href))
    return result


def fetch_collections(
    caps: Capabilities, auth: ConnectionAuth, feedback: QgsFeedback | None = None
) -> list[Collection]:
    """All collections; /collections is paginated through rel=next links."""
    if not caps.collections_url:
        return _child_collections(caps.root_url, auth, feedback)
    collections: list[Collection] = []
    seen: set[str] = set()
    url: str | None = with_limit(caps.collections_url)
    for _ in range(MAX_PAGES):
        if not url or url in seen:
            break
        if seen:
            time.sleep(PAGE_PAUSE_S)
        seen.add(url)
        try:
            data = request_json(url, auth, feedback=feedback)
        except StacError as error:
            # some servers reject a limit they do not support
            if len(seen) > 1 or error.status != HTTP_BAD_REQUEST:
                raise
            url = caps.collections_url
            seen.add(url)
            data = request_json(url, auth, feedback=feedback)
        collections.extend(parse_collections(data, url))
        next_link = find_link(parse_links(data.get("links"), url), "next")
        url = next_link.href if next_link else None
        if feedback is not None:
            if feedback.isCanceled():
                raise CanceledError
            feedback.setProgress(min(95.0, len(seen) * 10.0))
    return sorted(collections, key=lambda c: c.display_name.lower())
