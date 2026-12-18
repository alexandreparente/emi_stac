# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Phase 0 check against real catalogs; run from the QGIS Python console.

exec(open("/path/to/EmiStac/tests/integration/check_catalogs.py").read())
"""

from emi_stac.core.capabilities import detect_capabilities
from emi_stac.core.collection_service import fetch_collections
from emi_stac.core.search_service import build_search, run_search
from emi_stac.core.url_signing import signer_for
from emi_stac.models.search_params import SearchParams
from emi_stac.utils.authentication import ConnectionAuth

CATALOGS = {
    "Copernicus Data Space": (
        "https://stac.dataspace.copernicus.eu/v1",
        "sentinel-2-l2a",
    ),
    "Earth Search": ("https://earth-search.aws.element84.com/v1", "sentinel-2-l2a"),
    "INPE BDC": ("https://data.inpe.br/bdc/stac/v1", "S2_L2A-1"),
    "Planetary Computer": (
        "https://planetarycomputer.microsoft.com/api/stac/v1",
        "sentinel-2-l2a",
    ),
}
BBOX = [-46.0, -24.0, -45.0, -23.0]
POLYGON = {
    "type": "Polygon",
    "coordinates": [[[-46, -24], [-45, -24], [-45.5, -23], [-46, -24]]],
}


def check(name: str, url: str, collection: str) -> None:
    auth = ConnectionAuth()
    caps = detect_capabilities(url, auth)
    print(
        f"\n== {name}: api={caps.is_api} get={caps.search_get} "
        f"post={caps.search_post} cql2-text={caps.filter_cql2_text} "
        f"cql2-json={caps.filter_cql2_json} query={caps.query} "
        f"cloud-mode={caps.cloud_filter_mode().value}"
    )
    collections = fetch_collections(caps, auth)
    print(f"collections: {len(collections)}")
    for label, params in (
        ("bbox+cloud", SearchParams([collection], bbox=BBOX, max_cloud=20, limit=5)),
        ("intersects", SearchParams([collection], intersects=POLYGON, limit=5)),
    ):
        plan = build_search(params, caps)
        page = run_search(plan.request, auth, plan.client_filter)
        signer = signer_for(url)
        if signer:
            signer.sign_items(page.items)
        first = page.items[0] if page.items else None
        thumb = first.thumbnail if first else None
        print(
            f"{label}: {plan.request.method} matched={page.number_matched} "
            f"returned={len(page.items)} client-filtered={page.client_filtered} "
            f"next={page.next_link.method if page.next_link else None} "
            f"thumbnail={thumb.key if thumb else None}"
        )


for catalog_name, (catalog_url, collection_id) in CATALOGS.items():
    try:
        check(catalog_name, catalog_url, collection_id)
    except Exception as exc:
        print(f"\n== {catalog_name}: FAILED {exc}")
