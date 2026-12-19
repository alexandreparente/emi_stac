# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Blocking JSON requests, meant to run inside QgsTask.run()."""

import contextlib
import json
import time
from email.utils import parsedate_to_datetime
from typing import Any

from qgis.core import QgsBlockingNetworkRequest, QgsFeedback
from qgis.PyQt.QtCore import QByteArray, QCoreApplication, QUrl
from qgis.PyQt.QtNetwork import QNetworkRequest

from emi_stac.utils.authentication import (
    ConnectionAuth,
    apply_request_auth,
    is_s3_auth,
)
from emi_stac.utils.logging import log

JSON_TYPES = ("application/json", "application/geo+json")
HTTP_UNAUTHORIZED = 401
HTTP_FORBIDDEN = 403
HTTP_NOT_FOUND = 404
HTTP_ERROR = 400
# rate limiting and transient gateway errors
RETRY_STATUSES = (429, 502, 503, 504)
MAX_RETRIES = 3
MAX_RETRY_WAIT_S = 30.0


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
            "EmiSTAC",
            "Access denied (HTTP {status}). Check the connection credentials.",
        )
    elif status == HTTP_NOT_FOUND:
        text = QCoreApplication.translate(
            "EmiSTAC", "Resource not found (HTTP {status})."
        )
    elif status is not None and status >= HTTP_ERROR:
        text = QCoreApplication.translate(
            "EmiSTAC", "The server returned HTTP {status}."
        )
    else:
        text = QCoreApplication.translate("EmiSTAC", "Network error.")
    text = text.format(status=status)
    return f"{text} {detail}".strip()


def retry_delay(retry_after: str, attempt: int) -> float:
    """Seconds to wait: the server's Retry-After when given, else 1, 2, 4..."""
    value = (retry_after or "").strip()
    delay = float(2**attempt)
    if value.isdigit():
        delay = float(value)
    elif value:
        with contextlib.suppress(TypeError, ValueError):
            delay = parsedate_to_datetime(value).timestamp() - time.time()
    return min(max(delay, 0.5), MAX_RETRY_WAIT_S)


def _wait(seconds: float, feedback: QgsFeedback | None) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if feedback is not None and feedback.isCanceled():
            raise CanceledError
        time.sleep(min(0.1, end - time.monotonic()))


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

    payload = None
    if method.upper() == "POST":
        request.setHeader(
            QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json"
        )
        payload = QByteArray(json.dumps(body or {}).encode("utf-8"))

    for attempt in range(MAX_RETRIES + 1):
        blocking = QgsBlockingNetworkRequest()
        if auth.auth_cfg and not is_s3_auth(auth.auth_cfg):
            blocking.setAuthCfg(auth.auth_cfg)
        log(f"{method} {url}")
        if payload is not None:
            error = blocking.post(request, payload, True, feedback)
        else:
            error = blocking.get(request, True, feedback)
        if feedback is not None and feedback.isCanceled():
            raise CanceledError

        reply = blocking.reply()
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        status = int(status) if status else None
        if (
            error == QgsBlockingNetworkRequest.ErrorCode.NoError
            or status not in RETRY_STATUSES
            or attempt == MAX_RETRIES
        ):
            break
        retry_after = bytes(reply.rawHeader(b"Retry-After")).decode("latin-1")
        delay = retry_delay(retry_after, attempt)
        log(f"HTTP {status}, retrying {url} in {delay:.1f} s")
        _wait(delay, feedback)

    content = bytes(reply.content())
    if error != QgsBlockingNetworkRequest.ErrorCode.NoError:
        if status:
            raise StacError(http_error_message(status, _error_detail(content)), status)
        raise StacError(blocking.errorMessage())
    try:
        return json.loads(content)
    except ValueError as exc:
        raise StacError(
            QCoreApplication.translate(
                "EmiSTAC", "The server response is not valid JSON."
            )
        ) from exc
