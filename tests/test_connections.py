# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.core import QgsHttpHeaders, QgsSettings, QgsStacConnection
from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtNetwork import QNetworkRequest

from emi_stac.core.connections import connection_info, connection_names
from emi_stac.core.default_providers import (
    DEFAULT_PROVIDERS,
    add_missing_providers,
    register_providers_once,
)
from emi_stac.utils.authentication import (
    ConnectionAuth,
    apply_request_auth,
    gdal_options,
    register_gdal_credentials,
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


def _remove_defaults():
    for name, _url in DEFAULT_PROVIDERS:
        QgsStacConnection.deleteConnection(name)


def test_default_providers_skip_existing_name_or_url():
    _remove_defaults()
    _add("My Earth Search", url="https://earth-search.aws.element84.com/v1/")
    _add("Planetary Computer", url="https://example.org/custom")
    try:
        added = add_missing_providers()
        assert added == ["Copernicus Data Space", "INPE Data Cube"]
        assert connection_info("Planetary Computer").url == "https://example.org/custom"
        assert add_missing_providers() == []
    finally:
        _remove_defaults()
        QgsStacConnection.deleteConnection("My Earth Search")


def test_default_providers_registered_once():
    _remove_defaults()
    QgsSettings().remove("EmiSTAC/connections/defaultsRegistered")
    try:
        assert len(register_providers_once()) == len(DEFAULT_PROVIDERS)
        QgsStacConnection.deleteConnection("Earth Search")
        assert register_providers_once() == []
        assert "Earth Search" not in connection_names()
    finally:
        _remove_defaults()


def test_gdal_retries_scoped_to_host():
    from osgeo import gdal

    url = "https://data.example.org/bdc/a.tif"
    try:
        assert register_gdal_credentials(url, ConnectionAuth()) is False
        option = gdal.GetPathSpecificOption(
            "/vsicurl/https://data.example.org/bdc/a.tif", "GDAL_HTTP_MAX_RETRY"
        )
        assert option == "5"
    finally:
        gdal.ClearPathSpecificOptions()


def test_gdal_headers_are_dropped_with_the_authentication():
    from osgeo import gdal

    url = "https://headers.example.org/a.tif"
    path = "/vsicurl/" + url

    def header():
        return gdal.GetPathSpecificOption(path, "GDAL_HTTP_HEADERS")

    try:
        auth = ConnectionAuth(headers={"X-Key": "one"})
        assert register_gdal_credentials(url, auth) is True
        assert header().lower() == "x-key: one"
        assert register_gdal_credentials(url, ConnectionAuth()) is False
        assert header() is None
    finally:
        gdal.ClearPathSpecificOptions()


def test_settings_restore_one_provider():

    from emi_stac.ui.provider_list import EXISTS_ROLE
    from emi_stac.ui.settings_dialog import SettingsDialog

    _remove_defaults()
    _add("Earth Search", url="https://earth-search.aws.element84.com/v1")
    try:
        dialog = SettingsDialog()
        providers = dialog.providers
        exists = [
            providers.list.item(r).data(EXISTS_ROLE)
            for r in range(providers.list.count())
        ]
        assert exists == [False, True, False, False]
        providers.restore(0)  # Copernicus Data Space only
        assert "Copernicus Data Space" in connection_names()
        assert "INPE Data Cube" not in connection_names()
        assert providers.list.item(0).data(EXISTS_ROLE)
        assert dialog.providers_restored
        dialog.deleteLater()
    finally:
        _remove_defaults()
