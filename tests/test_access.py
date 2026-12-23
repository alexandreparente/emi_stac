# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from qgis.testing.mocked import get_iface

from emi_stac.core import access
from emi_stac.core.access import (
    AccessDeniedError,
    denied_kind,
    open_dataset,
)
from emi_stac.core.download_service import (
    DownloadRequest,
    DownloadResult,
    DownloadStatus,
)
from emi_stac.models.asset import Asset
from emi_stac.models.item import Item
from emi_stac.ui.dock_widget import EmiStacDock

AWS_MISSING = (
    "InvalidCredentials: No valid AWS credentials found. For authenticated "
    "requests, you need to set AWS_SECRET_ACCESS_KEY, AWS_ACCESS_KEY_ID"
)


@pytest.mark.parametrize(
    ("path", "message", "kind"),
    [
        ("/vsis3/usgs-landsat/a.tif", AWS_MISSING, access.S3),
        ("/vsis3/naip-analytic/a.tif", "AccessDenied: Access Denied", access.S3),
        ("/vsicurl/https://x.org/a.tif", "HTTP response code: 403", access.HTTP),
        ("/vsicurl/https://x.org/a.tif", "HTTP response code: 401", access.HTTP),
        ("/vsicurl/https://x.org/a.tif", "HTTP response code: 404", ""),
        (
            "/vsis3/usgs-landsat/a.tif",
            "HTTP response code on https://usgs-landsat.s3.amazonaws.com/a.tif: 403",
            access.S3,
        ),
        (
            "/vsis3/b/403/a.tif",
            "HTTP response code on https://b.s3.amazonaws.com/403/a.tif: 404",
            "",
        ),
        ("/vsis3/bucket/a.tif", "not recognized as a supported file format", ""),
        ("/tmp/a.tif", "No such file or directory", ""),
    ],
)
def test_denied_kind(path, message, kind):
    assert denied_kind(path, message) == kind


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(403 if "secret" in self.path else 404)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_HEAD = do_GET

        def log_message(self, *_args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def test_open_dataset_tells_a_refused_access(server):
    with pytest.raises(AccessDeniedError) as denied:
        open_dataset(f"/vsicurl/{server}/secret/a.tif")
    assert denied.value.kind == access.HTTP
    with pytest.raises(RuntimeError) as missing:
        open_dataset(f"/vsicurl/{server}/missing/a.tif")
    assert not isinstance(missing.value, AccessDeniedError)


@pytest.fixture
def dock():
    widget = EmiStacDock(get_iface())
    yield widget
    widget.shutdown()
    widget.deleteLater()


def _opened_pages(dock, monkeypatch):
    pages = []
    monkeypatch.setattr(dock.iface, "openDataSourceManagerPage", pages.append)
    return pages


def _click(dock, choice):
    from qgis.PyQt.QtWidgets import QPushButton

    card = dock.notice.cards[-1]
    next(b for b in card.findChildren(QPushButton) if b.text() == choice).click()
    assert card not in dock.notice.cards


@pytest.mark.parametrize(
    ("href", "kind", "advice"),
    [
        ("s3://usgs-landsat/a.tif", access.S3, 'choose an "AWS S3"'),
        ("https://data.example.org/a.tif", access.HTTP, "HTTP 401 or 403"),
    ],
)
def test_layer_without_credentials_says_so(dock, monkeypatch, href, kind, advice):
    from emi_stac.tasks import layer_task
    from emi_stac.tasks.layer_task import LayerTask
    from emi_stac.utils.authentication import ConnectionAuth

    def refuse(path):
        raise AccessDeniedError(kind, path)

    monkeypatch.setattr(layer_task, "open_dataset", refuse)
    asset = Asset(key="red", href=href, media_type="image/tiff; application=geotiff")
    task = LayerTask("scene red", asset, ConnectionAuth(), check_overviews=True)
    task.finished(task.run())
    assert task.denied == kind
    assert task.layer is None

    pages = _opened_pages(dock, monkeypatch)
    item = Item.from_dict({"id": "scene", "collection": "c", "assets": {}})
    dock._on_layer_done(task, item)
    text = dock.notice.cards[-1].text.text()
    assert "red" in text
    assert advice in text
    _click(dock, "Edit connection")
    assert pages == ["stac"]


def test_refused_s3_keys_are_to_be_checked(dock, monkeypatch):
    from emi_stac.ui import dock_widget

    monkeypatch.setattr(dock_widget, "is_s3_auth", lambda _cfg: True)
    dock._warn_denied("red", access.S3)
    text = dock.notice.cards[-1].text.text()
    assert "refused the keys" in text
    assert "choose an" not in text


def test_edit_connection_selects_the_one_of_the_results(dock, monkeypatch):
    from emi_stac.core import connections
    from emi_stac.core.connections import ConnectionInfo

    selected = []
    monkeypatch.setattr(connections, "set_selected_connection", selected.append)
    pages = _opened_pages(dock, monkeypatch)
    monkeypatch.setattr(dock.session, "connection", ConnectionInfo("cdse", "https://c"))
    dock._warn_denied("red", access.S3)
    assert '"cdse"' in dock.notice.cards[-1].text.text()
    _click(dock, "Edit connection")
    assert selected == ["cdse"]
    assert pages == ["stac"]


def test_composition_without_credentials_says_so(dock, monkeypatch, tmp_path):
    from emi_stac.core import recipes, rgb_composer
    from emi_stac.tasks.vrt_task import VrtTask

    def refuse(path):
        raise AccessDeniedError(access.S3, path)

    monkeypatch.setattr(rgb_composer, "open_dataset", refuse)
    paths = [f"/vsis3/usgs-landsat/{b}.tif" for b in ("B4", "B3", "B2")]
    natural = recipes.builtin(recipes.RGB, "natural_color")
    task = VrtTask("scene Natural color", paths, str(tmp_path / "a.vrt"), natural)
    task.finished(task.run())
    assert task.denied == access.S3
    assert task.layer is None

    pages = _opened_pages(dock, monkeypatch)
    dock._on_vrt_done(task)
    _click(dock, "Edit connection")
    assert pages == ["stac"]


@pytest.mark.parametrize(
    ("denied", "expected"),
    [(access.S3, "Edit connection"), (access.HTTP, "Edit connection"), ("", None)],
)
def test_refused_download_says_so(dock, tmp_path, denied, expected):
    from qgis.PyQt.QtWidgets import QPushButton

    for card in list(dock.notice.cards):
        card.dismiss()
    request = DownloadRequest("s3://b/a.tif", tmp_path / "a.tif", label="scene red")
    dock.downloads.finished.emit(
        DownloadResult(request, DownloadStatus.FAILED, "HTTP 404", denied)
    )
    card = dock.notice.cards[-1]
    assert "scene red" in card.text.text()
    buttons = [b.text() for b in card.findChildren(QPushButton) if b.text()]
    if expected is None:
        assert "Edit connection" not in buttons
        assert "HTTP 404" in card.text.text()
    else:
        assert expected in buttons
