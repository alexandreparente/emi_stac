# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-2.0-or-later

"""Blocking JSON requests, meant to run inside QgsTask.run()."""

import json
from typing import Any

from qgis.core import QgsBlockingNetworkRequest, QgsFeedback
from qgis.PyQt.QtCore import QByteArray, QCoreApplication, QUrl
from qgis.PyQt.QtNetwork import QNetworkRequest

from emi_stac.utils.authentication import ConnectionAuth, apply_request_auth
from emi_stac.utils.logging import log

JSON_TYPES = ("application/json", "application/geo+json")
HTTP_UNAUTHORIZED = 401
HTTP_FORBIDDEN = 403
HTTP_NOT_FOUND = 404
HTTP_ERROR = 400


class StacError(Exception):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class CanceledError(Exception):
    pass


def _error_detail(content: bytes) -> str:
    try:
        data = json.loads(content)
    except ValueError:
        return ""
    if isinstance(data, dict):
        return str(data.get("description") or data.get("detail") or "")
    return ""


def http_error_message(status: int | None, detail: str = "") -> str:
    if status in (HTTP_UNAUTHORIZED, HTTP_FORBIDDEN):
        text = QCoreApplication.translate(
            "emiSTAC",
            "Access denied (HTTP {status}). Check the connection credentials.",
        )
    elif status == HTTP_NOT_FOUND:
        text = QCoreApplication.translate(
            "emiSTAC", "Resource not found (HTTP {status})."
        )
    elif status is not None and status >= HTTP_ERROR:
        text = QCoreApplication.translate(
            "emiSTAC", "The server returned HTTP {status}."
        )
    else:
        text = QCoreApplication.translate("emiSTAC", "Network error.")
    text = text.format(status=status)
    return f"{text} {detail}".strip()


def request_json(
    url: str,
    auth: ConnectionAuth,
    method: str = "GET",
    body: dict | None = None,
    feedback: QgsFeedback | None = None,
    extra_headers: dict | None = None,
) -> Any:
    """Fetch and decode a JSON document; raise StacError on any failure."""
    request = QNetworkRequest(QUrl(url))
    request.setRawHeader(b"Accept", b"application/geo+json, application/json")
    for key, val in (extra_headers or {}).items():
        request.setRawHeader(key.encode(), str(val).encode())
    request = apply_request_auth(request, auth, include_auth_cfg=False)

    blocking = QgsBlockingNetworkRequest()
    if auth.auth_cfg:
        blocking.setAuthCfg(auth.auth_cfg)

    log(f"{method} {url}")
    if method.upper() == "POST":
        request.setHeader(
            QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json"
        )
        payload = QByteArray(json.dumps(body or {}).encode("utf-8"))
        error = blocking.post(request, payload, True, feedback)
    else:
        error = blocking.get(request, True, feedback)

    if feedback is not None and feedback.isCanceled():
        raise CanceledError

    reply = blocking.reply()
    status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
    content = bytes(reply.content())
    if error != QgsBlockingNetworkRequest.ErrorCode.NoError:
        if status:
            raise StacError(
                http_error_message(int(status), _error_detail(content)), int(status)
            )
        raise StacError(blocking.errorMessage())
    try:
        return json.loads(content)
    except ValueError as exc:
        raise StacError(
            QCoreApplication.translate(
                "emiSTAC", "The server response is not valid JSON."
            )
        ) from exc
