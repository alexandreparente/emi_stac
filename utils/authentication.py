# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Applies the credentials of a QGIS STAC connection to requests and GDAL."""

import base64
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from qgis.core import QgsApplication, QgsHttpHeaders
from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtNetwork import QNetworkRequest

try:
    from osgeo import gdal
except ImportError:  # pragma: no cover
    gdal = None


@dataclass(frozen=True)
class ConnectionAuth:
    """In-memory credentials read from a QGIS connection at use time."""

    auth_cfg: str = ""
    username: str = ""
    password: str = field(default="", repr=False)
    headers: dict = field(default_factory=dict, repr=False)

    @property
    def is_empty(self) -> bool:
        return not (self.auth_cfg or self.username or self.headers)

    @property
    def only_auth_cfg(self) -> bool:
        return not (self.username or self.headers)


def same_host(url_a: str, url_b: str) -> bool:
    a, b = urlsplit(url_a), urlsplit(url_b)
    return (a.scheme, a.hostname, a.port) == (b.scheme, b.hostname, b.port)


def basic_auth_value(username: str, password: str) -> bytes:
    token = base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
    return f"Basic {token}".encode("ascii")


def apply_request_auth(
    request: QNetworkRequest,
    auth: ConnectionAuth,
    *,
    include_auth_cfg: bool = True,
) -> QNetworkRequest:
    """Return the request with headers, basic auth and (optionally) authcfg."""
    if auth.headers:
        QgsHttpHeaders(auth.headers).updateNetworkRequest(request)
    if auth.username:
        request.setRawHeader(
            b"Authorization", basic_auth_value(auth.username, auth.password)
        )
    if include_auth_cfg and auth.auth_cfg:
        # PyQGIS returns the updated copy instead of changing the argument.
        ok, updated = QgsApplication.authManager().updateNetworkRequest(
            request, auth.auth_cfg
        )
        if ok:
            request = updated
    return request


def request_headers(url: str, auth: ConnectionAuth) -> dict[str, str]:
    """All headers the connection adds to a request, authcfg included."""
    request = apply_request_auth(QNetworkRequest(QUrl(url)), auth)
    return {
        bytes(name).decode("latin-1"): bytes(request.rawHeader(name)).decode("latin-1")
        for name in request.rawHeaderList()
    }


def gdal_options(url: str, auth: ConnectionAuth) -> dict[str, str]:
    """GDAL config options that reproduce the connection credentials."""
    if auth.is_empty:
        return {}
    headers = request_headers(url, auth)
    if not headers:
        return {}
    lines = "\r\n".join(f"{k}: {v}" for k, v in headers.items())
    return {"GDAL_HTTP_HEADERS": lines}


def gdal_path_prefix(url: str) -> str:
    parts = urlsplit(url)
    return f"/vsicurl/{parts.scheme}://{parts.netloc}/"


def register_gdal_credentials(url: str, auth: ConnectionAuth) -> bool:
    """Scope credentials to the asset host; GDAL does not read QGIS authcfg."""
    if gdal is None:
        return False
    options = gdal_options(url, auth)
    if not options:
        return False
    prefix = gdal_path_prefix(url)
    for key, val in options.items():
        gdal.SetPathSpecificOption(prefix, key, val)
    return True


def clear_gdal_credentials() -> None:
    if gdal is not None:
        gdal.ClearPathSpecificOptions()
