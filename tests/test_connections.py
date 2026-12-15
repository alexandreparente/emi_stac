# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-2.0-or-later

from qgis.core import QgsHttpHeaders, QgsStacConnection
from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtNetwork import QNetworkRequest

from emi_stac.core.connections import connection_info, connection_names
from emi_stac.utils.authentication import (
    ConnectionAuth,
    apply_request_auth,
    gdal_options,
)
from emi_stac.utils.logging import mask_secrets


def _add(name, **kwargs):
    data = QgsStacConnection.Data()
    data.url = kwargs.get("url", "https://example.org/stac/v1")
    data.username = kwargs.get("username", "")
    data.password = kwargs.get("password", "")
    data.httpHeaders = QgsHttpHeaders(kwargs.get("headers", {}))
    QgsStacConnection.addConnection(name, data)


def test_reads_connection_from_qgis():
    _add("emistac-test", username="user", password="secret", headers={"X-Key": "k"})
    try:
        assert "emistac-test" in connection_names()
        info = connection_info("emistac-test")
        assert info.url == "https://example.org/stac/v1"
        assert info.auth.username == "user"
        assert info.auth.headers["X-Key"] == "k"
        assert "secret" not in repr(info)
    finally:
        QgsStacConnection.deleteConnection("emistac-test")
    assert connection_info("emistac-test") is None


def test_apply_request_auth():
    auth = ConnectionAuth(username="u", password="p", headers={"X-Key": "k"})
    request = apply_request_auth(QNetworkRequest(QUrl("https://example.org")), auth)
    assert bytes(request.rawHeader(b"Authorization")) == b"Basic dTpw"
    assert bytes(request.rawHeader(b"X-Key")) == b"k"


def test_gdal_options():
    auth = ConnectionAuth(headers={"X-Key": "k"})
    options = gdal_options("https://example.org/a.tif", auth)
    # Qt6 lowercases header names; HTTP header names are case-insensitive.
    assert options["GDAL_HTTP_HEADERS"].lower() == "x-key: k"
    assert gdal_options("https://example.org/a.tif", ConnectionAuth()) == {}


def test_mask_secrets():
    text = mask_secrets(
        "GET https://a.blob.core.windows.net/c/x.tif?st=1&se=2&sig=abc "
        "Authorization: Basic dTpw https://user:pw@host/x"
    )
    assert "abc" not in text
    assert "dTpw" not in text
    assert "user:pw" not in text
