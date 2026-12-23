# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Applies the credentials of a QGIS STAC connection to requests and GDAL."""

import base64
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from qgis.core import QgsApplication, QgsAuthMethodConfig, QgsHttpHeaders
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


# QGIS method that holds an AWS access key, secret key and region.
AWS_S3_METHOD = "AWSS3"


def is_s3_auth(auth_cfg: str) -> bool:
    """An "AWS S3" configuration: its keys go to GDAL, not to HTTP requests."""
    if not auth_cfg:
        return False
    return QgsApplication.authManager().configAuthMethodKey(auth_cfg) == AWS_S3_METHOD


@dataclass(frozen=True)
class S3Keys:
    access_key: str
    secret_key: str = field(repr=False)
    region: str = ""


def s3_keys(auth: ConnectionAuth) -> S3Keys | None:
    """Keys of the connection when its authentication is an "AWS S3" one."""
    if not is_s3_auth(auth.auth_cfg):
        return None
    config = QgsAuthMethodConfig()
    QgsApplication.authManager().loadAuthenticationConfig(auth.auth_cfg, config, True)
    access_key = config.config("username")
    secret_key = config.config("password")
    if not access_key or not secret_key:
        return None
    return S3Keys(access_key, secret_key, config.config("region"))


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
    if include_auth_cfg and auth.auth_cfg and not is_s3_auth(auth.auth_cfg):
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


# Without them GDAL waits forever for a server that stops answering, and a
# canceled task cannot end.
GDAL_TIMEOUTS = {
    "GDAL_HTTP_CONNECTTIMEOUT": "15",
    "GDAL_HTTP_LOW_SPEED_TIME": "30",
    "GDAL_HTTP_LOW_SPEED_LIMIT": "1",
}
# Remote rasters are read in many range requests while the map is drawn. A
# rate limit (429) or a dropped connection used to leave empty tiles, so GDAL
# retries them, waiting longer each time.
GDAL_NETWORK_OPTIONS = {
    "GDAL_HTTP_MAX_RETRY": "5",
    "GDAL_HTTP_RETRY_DELAY": "1",
    "GDAL_HTTP_TCP_KEEPALIVE": "YES",
    # The folder listing is the one request that ignores the timeouts.
    "GDAL_DISABLE_READDIR_ON_OPEN": "TRUE",
    **GDAL_TIMEOUTS,
}


# Path prefix -> headers set on it, kept in memory only.
_registered: dict[str, str] = {}


def register_gdal_credentials(url: str, auth: ConnectionAuth) -> bool:
    """Scope retries and credentials to the asset host.

    GDAL does not read QGIS authcfg. Returns True when credentials were set.
    """
    if gdal is None:
        return False
    prefix = gdal_path_prefix(url)
    credentials = gdal_options(url, auth)
    for key, val in GDAL_NETWORK_OPTIONS.items():
        gdal.SetPathSpecificOption(prefix, key, val)
    headers = credentials.get("GDAL_HTTP_HEADERS", "")
    if headers != _registered.get(prefix, ""):
        # None drops the headers of an authentication that was removed.
        gdal.SetPathSpecificOption(prefix, "GDAL_HTTP_HEADERS", headers or None)
        # GDAL remembers refused files and would not ask for them again.
        gdal.VSICurlPartialClearCache(prefix)
        _registered[prefix] = headers
    return bool(credentials)
