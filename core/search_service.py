# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Builds /search requests (GET or POST), parses pages and filters locally."""

import json
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urlencode

from qgis.core import QgsFeedback, QgsGeometry

from emi_stac.core.queryables import cql2_json, cql2_text, matches, query_extension
from emi_stac.models.catalog import Capabilities, CloudFilterMode, ItemPage
from emi_stac.models.item import Item
from emi_stac.models.link import Link, find_link, parse_links
from emi_stac.models.search_params import (
    Condition,
    SearchParams,
    SortOrder,
    like_matches,
)
from emi_stac.utils.authentication import ConnectionAuth
from emi_stac.utils.geometry import bbox_to_geometry, geojson_to_geometry
from emi_stac.utils.network import CanceledError, request_json


@dataclass
class SearchRequest:
    method: str
    url: str
    body: dict | None = None
    headers: dict = field(default_factory=dict)


@dataclass
class ClientFilter:
    """Filters the server could not apply."""

    max_cloud: float | None = None
    intersects: dict | None = None
    start: datetime | None = None
    end: datetime | None = None
    conditions: list[Condition] = field(default_factory=list)
    ids: list[str] = field(default_factory=list)
    # Checked here too, in case the catalog ignores the filter.
    id_pattern: str = ""

    @property
    def active(self) -> bool:
        return bool(self.conditions or self.ids or self.id_pattern) or any(
            v is not None
            for v in (self.max_cloud, self.intersects, self.start, self.end)
        )


@dataclass
class SearchPlan:
    request: SearchRequest
    client_filter: ClientFilter
    cloud_mode: CloudFilterMode
    # Set when the catalog does not sort: the loaded items are sorted here.
    local_sort: SortOrder | None = None


def sort_items(items: list[Item], order: SortOrder) -> list[Item]:
    """Local sort; items without the date or cloud cover go last."""
    if order == SortOrder.LEAST_CLOUDY:
        known = [it for it in items if it.cloud_cover is not None]
        rest = [it for it in items if it.cloud_cover is None]
        return sorted(known, key=lambda it: it.cloud_cover) + rest
    known = [it for it in items if it.acquired is not None]
    rest = [it for it in items if it.acquired is None]
    known.sort(key=lambda it: it.acquired, reverse=order == SortOrder.NEWEST)
    return known + rest


STATIC = "STATIC"


def build_static_browse(params: SearchParams, collection_url: str) -> SearchPlan:
    """Static catalogs: list item links and filter everything locally."""
    intersects = params.intersects
    if intersects is None and params.bbox is not None:
        intersects = json.loads(bbox_to_geometry(params.bbox).asJson(7))
    client = ClientFilter(
        max_cloud=params.max_cloud if params.has_cloud_filter else None,
        intersects=intersects,
        start=params.start,
        end=params.end,
        conditions=list(params.filters),
        ids=list(params.ids),
        id_pattern=params.id_pattern(),
    )
    request = SearchRequest(
        STATIC, collection_url, {"offset": 0, "limit": params.limit}
    )
    return SearchPlan(request, client, CloudFilterMode.CLIENT, params.sort)


def build_search(params: SearchParams, caps: Capabilities) -> SearchPlan:
    # The cloud limit and the other filters travel together.
    cloud_mode = (
        caps.cloud_filter_mode() if params.conditions() else CloudFilterMode.NONE
    )
    if params.id_text and cloud_mode == CloudFilterMode.QUERY:
        cloud_mode = CloudFilterMode.CLIENT  # the query extension has no like
    use_intersects = params.intersects is not None and caps.search_post
    needs_post = (
        use_intersects
        or cloud_mode in (CloudFilterMode.CQL2_JSON, CloudFilterMode.QUERY)
        or not caps.search_get
    )
    client = ClientFilter(id_pattern=params.id_pattern())
    if cloud_mode == CloudFilterMode.CLIENT and not params.id_text:
        client.max_cloud = params.max_cloud if params.has_cloud_filter else None
        client.conditions = list(params.filters)
    if params.intersects is not None and not use_intersects:
        client.intersects = params.intersects

    if needs_post:
        request = _post_request(params, caps, cloud_mode, use_intersects=use_intersects)
    else:
        request = _get_request(params, caps, cloud_mode)
    local_sort = None if caps.sort else params.sort
    return SearchPlan(request, client, cloud_mode, local_sort)


def _bbox(params: SearchParams) -> list[float] | None:
    if params.bbox is not None:
        return params.bbox
    if params.intersects is not None:
        box = geojson_to_geometry(params.intersects).boundingBox()
        return [box.xMinimum(), box.yMinimum(), box.xMaximum(), box.yMaximum()]
    return None


def _get_request(
    params: SearchParams, caps: Capabilities, cloud_mode: CloudFilterMode
) -> SearchRequest:
    query: dict[str, str] = {"limit": str(params.limit)}
    if params.collections:
        query["collections"] = ",".join(params.collections)
    if params.ids:
        query["ids"] = ",".join(params.ids)
    bbox = _bbox(params)
    if bbox is not None:
        query["bbox"] = ",".join(f"{v:g}" for v in bbox)
    datetime_range = params.datetime_range()
    if datetime_range:
        query["datetime"] = datetime_range
    if cloud_mode == CloudFilterMode.CQL2_TEXT:
        query["filter"] = cql2_text(params.conditions())
        query["filter-lang"] = "cql2-text"
    sortby = params.sortby_get() if caps.sort else None
    if sortby:
        query["sortby"] = sortby
    url = f"{caps.search_url}?{urlencode(query, safe=',/:')}"
    return SearchRequest("GET", url)


def _post_request(
    params: SearchParams,
    caps: Capabilities,
    cloud_mode: CloudFilterMode,
    *,
    use_intersects: bool,
) -> SearchRequest:
    body: dict = {"limit": params.limit}
    if params.collections:
        body["collections"] = params.collections
    if params.ids:
        body["ids"] = params.ids
    if use_intersects:
        body["intersects"] = params.intersects
    else:
        bbox = _bbox(params)
        if bbox is not None:
            body["bbox"] = bbox
    datetime_range = params.datetime_range()
    if datetime_range:
        body["datetime"] = datetime_range
    if cloud_mode in (CloudFilterMode.CQL2_JSON, CloudFilterMode.CQL2_TEXT):
        if caps.filter_cql2_json:
            body["filter-lang"] = "cql2-json"
            body["filter"] = cql2_json(params.conditions())
        else:
            body["filter-lang"] = "cql2-text"
            body["filter"] = cql2_text(params.conditions())
    elif cloud_mode == CloudFilterMode.QUERY:
        body["query"] = query_extension(params.conditions())
    sortby = params.sortby_post() if caps.sort else None
    if sortby:
        body["sortby"] = sortby
    return SearchRequest("POST", caps.search_url, body)


def next_request(link: Link, previous: SearchRequest) -> SearchRequest:
    """Follow rel=next, honouring method, body, merge and headers."""
    if link.method == STATIC:
        return SearchRequest(STATIC, link.href, link.body)
    if link.method == "POST":
        body = link.body or {}
        if link.merge and previous.body:
            body = {**previous.body, **body}
        return SearchRequest("POST", link.href, body, dict(link.headers))
    return SearchRequest("GET", link.href, None, dict(link.headers))


def parse_item_page(
    data: dict, base_url: str = "", item_assets: dict | None = None
) -> ItemPage:
    """item_assets maps collection id to the collection item_assets."""
    item_assets = item_assets or {}
    items = []
    for feature in data.get("features") or []:
        if not isinstance(feature, dict):
            continue
        collection_id = feature.get("collection") or ""
        items.append(Item.from_dict(feature, item_assets.get(collection_id), base_url))
    context = data.get("context") or {}
    matched = data.get("numberMatched", context.get("matched"))
    returned = data.get("numberReturned", context.get("returned"))
    next_link = find_link(parse_links(data.get("links"), base_url), "next")
    return ItemPage(
        items=items,
        number_matched=matched if isinstance(matched, int) else None,
        number_returned=returned if isinstance(returned, int) else len(items),
        next_link=next_link,
    )


def item_matches(item: Item, client: ClientFilter, area: QgsGeometry | None) -> bool:
    if client.ids and item.id not in client.ids:
        return False
    if client.id_pattern and not like_matches(item.id, client.id_pattern):
        return False
    # Items without eo:cloud_cover are kept and shown as unknown.
    if client.max_cloud is not None:
        cloud = item.cloud_cover
        if cloud is not None and cloud > client.max_cloud:
            return False
    if not all(matches(item.properties, c) for c in client.conditions):
        return False
    acquired = item.acquired
    if acquired is not None:
        if client.start is not None and acquired < client.start:
            return False
        if client.end is not None and acquired > client.end:
            return False
    if area is not None and not area.isEmpty():
        footprint = geojson_to_geometry(item.geometry)
        if not footprint.isEmpty() and not footprint.intersects(area):
            return False
    return True


def apply_client_filter(page: ItemPage, client: ClientFilter) -> ItemPage:
    if not client.active:
        return page
    area = geojson_to_geometry(client.intersects) if client.intersects else None
    kept = [item for item in page.items if item_matches(item, client, area)]
    page.client_filtered = len(page.items) - len(kept)
    page.items = kept
    return page


def browse_static(
    request: SearchRequest,
    auth: ConnectionAuth,
    item_assets: dict | None,
    feedback: QgsFeedback | None,
) -> ItemPage:
    body = request.body or {}
    offset, limit = int(body.get("offset", 0)), int(body.get("limit", 50))
    collection = request_json(request.url, auth, feedback=feedback)
    links = [
        lk
        for lk in parse_links(collection.get("links"), request.url)
        if lk.rel == "item"
    ]
    assets = (item_assets or {}).get(collection.get("id", ""))
    items = []
    for link in links[offset : offset + limit]:
        if feedback is not None and feedback.isCanceled():
            raise CanceledError
        data = request_json(link.href, auth, feedback=feedback)
        if isinstance(data, dict):
            items.append(
                Item.from_dict(data, assets or data.get("item_assets"), link.href)
            )
    next_link = None
    if offset + limit < len(links):
        next_link = Link(
            request.url,
            "next",
            method=STATIC,
            body={"offset": offset + limit, "limit": limit},
        )
    return ItemPage(items, len(links), len(items), next_link)


def run_search(
    request: SearchRequest,
    auth: ConnectionAuth,
    client: ClientFilter,
    item_assets: dict | None = None,
    feedback: QgsFeedback | None = None,
) -> ItemPage:
    if request.method == STATIC:
        page = browse_static(request, auth, item_assets, feedback)
        return apply_client_filter(page, client)
    data = request_json(
        request.url,
        auth,
        method=request.method,
        body=request.body,
        feedback=feedback,
        extra_headers=request.headers,
    )
    page = parse_item_page(data or {}, request.url, item_assets)
    return apply_client_filter(page, client)


def describe_request(request: SearchRequest) -> str:
    if request.body is None:
        return f"{request.method} {request.url}"
    return f"{request.method} {request.url} {json.dumps(request.body)}"
