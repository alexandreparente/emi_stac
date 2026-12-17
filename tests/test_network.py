# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from emi_stac.core.collection_service import with_limit
from emi_stac.utils.authentication import ConnectionAuth
from emi_stac.utils.network import (
    MAX_RETRIES,
    MAX_RETRY_WAIT_S,
    StacError,
    request_json,
    retry_delay,
)

HITS: dict[str, int] = {}
LIMITED_HITS = 2


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        HITS[self.path] = HITS.get(self.path, 0) + 1
        if (
            self.path == "/limited"
            and HITS[self.path] <= 2
            or self.path == "/always-limited"
        ):
            self._too_many()
        elif self.path == "/missing":
            self.send_response(404)
            self.end_headers()
        else:
            body = json.dumps({"ok": True}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def _too_many(self):
        self.send_response(429)
        self.send_header("Retry-After", "0")
        self.send_header("Content-Length", "0")
        self.end_headers()


@pytest.fixture(scope="module")
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def test_retry_delay():
    assert retry_delay("", 0) == 1.0
    assert retry_delay("", 2) == 4.0
    assert retry_delay("3", 0) == 3.0
    assert retry_delay("0", 0) == 0.5
    assert retry_delay("3600", 0) == MAX_RETRY_WAIT_S
    assert retry_delay("Wed, 21 Oct 2015 07:28:00 GMT", 1) == 0.5
    assert retry_delay("garbage", 1) == 2.0


def test_request_json_retries_after_429(server):
    assert request_json(f"{server}/limited", ConnectionAuth()) == {"ok": True}
    assert HITS["/limited"] == LIMITED_HITS + 1


def test_request_json_gives_up(server):
    with pytest.raises(StacError) as error:
        request_json(f"{server}/always-limited", ConnectionAuth())
    assert error.value.status == 429
    assert HITS["/always-limited"] == MAX_RETRIES + 1


def test_request_json_does_not_retry_404(server):
    with pytest.raises(StacError):
        request_json(f"{server}/missing", ConnectionAuth())
    assert HITS["/missing"] == 1


def test_collections_url_gets_page_limit():
    base = "https://stac.dataspace.copernicus.eu/v1/collections"
    assert with_limit(base) == base + "?limit=100"
    assert with_limit(base + "?offset=10") == base + "?offset=10&limit=100"
    assert with_limit(base + "?limit=5") == base + "?limit=5"
