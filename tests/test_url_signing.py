# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import time
from datetime import datetime, timezone

import pytest
from qgis.core import QgsApplication
from qgis.testing.mocked import get_iface

from emi_stac.core import url_signing
from emi_stac.core.download_service import DownloadManager, DownloadRequest
from emi_stac.models.item import Item
from emi_stac.ui.dock_widget import EmiStacDock

HREF = "https://account.blob.core.windows.net/container/B04.tif"
LIFETIME_S = 45 * 60


def _iso(seconds: float) -> str:
    moment = datetime.fromtimestamp(seconds, timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def tokens(monkeypatch):
    """Numbered tokens valid for 45 minutes; returns the requested ones."""
    requested = []

    def request_json(*_args, **_kwargs):
        expiry = _iso(time.time() + LIFETIME_S)
        requested.append(expiry)
        number = len(requested)
        return {"token": f"se={expiry}&sig=t{number}", "msft:expiry": expiry}

    signer = url_signing.PlanetaryComputerSigner()
    monkeypatch.setattr(url_signing, "request_json", request_json)
    monkeypatch.setattr(url_signing, "_SIGNERS", [signer])
    return requested


def _expired(href: str = HREF) -> str:
    return f"{href}?se={_iso(time.time() - 60)}&sig=old"


def _wait(condition, timeout_s=10):
    deadline = time.time() + timeout_s
    while not condition() and time.time() < deadline:
        QgsApplication.processEvents()
        time.sleep(0.02)
    return condition()


def test_token_is_renewed_before_it_expires(tokens, monkeypatch):
    signer = url_signing.PlanetaryComputerSigner()
    first = signer.sign_href(HREF)
    assert signer.sign_href(HREF) == first
    now = time.time()
    monkeypatch.setattr(url_signing.time, "time", lambda: now + LIFETIME_S - 60)
    assert signer.needs_refresh(first)
    assert signer.sign_href(HREF).endswith("sig=t2")


def test_only_expired_signatures_are_renewed(tokens):
    valid = url_signing.PlanetaryComputerSigner().sign_href(HREF)
    for href in (HREF, valid, "https://example.org/a.tif?se=2000-01-01&sig=x"):
        assert not url_signing.needs_refresh(href)
        assert url_signing.refresh_href(href) == href
    renewed = url_signing.refresh_href(_expired())
    assert renewed.startswith(HREF + "?")
    assert "sig=old" not in renewed
    assert renewed.count("sig=") == 1


def test_download_renews_the_url_before_it_starts(tokens, tmp_path):
    dock = EmiStacDock(get_iface())
    request = DownloadRequest(_expired(), tmp_path / "a.tif")
    started = []
    dock._prepare_download(request, lambda: started.append(request.url))
    assert started == []
    assert _wait(lambda: started)
    assert started[0].endswith("sig=t1")
    dock.shutdown()
    dock.deleteLater()


def test_download_canceled_while_prepared_never_starts(tmp_path):
    waiting, results = [], []
    manager = DownloadManager(prepare=lambda _r, start: waiting.append(start))
    manager.finished.connect(results.append)
    request = DownloadRequest("https://example.org/a.tif", tmp_path / "a.tif")
    manager.enqueue(request)
    manager.cancel_all()
    assert [r.ok for r in results] == [False]
    waiting[0]()
    assert not manager.is_active(request.key)
    assert not (tmp_path / "a.tif.part").exists()


def test_layer_opens_with_a_renewed_url(tokens, monkeypatch):
    dock = EmiStacDock(get_iface())
    item = Item.from_dict(
        {
            "id": "i",
            "collection": "c",
            "assets": {"B04": {"href": _expired(), "type": "image/tiff"}},
        }
    )
    opened = []
    start = dock.registry.start
    monkeypatch.setattr(
        dock.registry,
        "start",
        lambda t: opened.append(t.asset.href) if hasattr(t, "asset") else start(t),
    )
    dock._add_asset(item, item.assets["B04"])
    assert _wait(lambda: opened)
    assert opened[0].endswith("sig=t1")
    dock.shutdown()
    dock.deleteLater()
