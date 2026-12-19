# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tells a refused access apart from other failures to open a raster."""

import re

from qgis.PyQt.QtCore import QCoreApplication

try:
    from osgeo import gdal
except ImportError:  # pragma: no cover
    gdal = None

# Kinds of refusal; each gets its own advice in the interface.
S3 = "s3"
HTTP = "http"

# Lowercase fragments of the GDAL messages for a refused access.
S3_SIGNS = (
    "invalidcredentials",
    "no valid aws credentials",
    "invalidaccesskeyid",
    "signaturedoesnotmatch",
    "accessdenied",
)
HTTP_SIGNS = ("unauthorized", "forbidden", "access denied")
# "HTTP response code: 403", "HTTP response code on <url>: 403"...
HTTP_DENIED_CODE = re.compile(r"http (response|error) code(?: on \S+)?:\s*40[13]\b")
HTTP_DENIED = (401, 403)


class AccessDeniedError(RuntimeError):
    """The provider refused to serve the file without valid credentials."""

    def __init__(self, kind: str, path: str) -> None:
        super().__init__(
            QCoreApplication.translate(
                "EmiSTAC", "Access denied, credentials required: {path}"
            ).format(path=path)
        )
        self.kind = kind
        self.path = path


def denied_kind(path: str, message: str) -> str:
    """S3, HTTP or "" for a GDAL error message about `path`."""
    text = message.lower()
    if not (
        any(sign in text for sign in (*S3_SIGNS, *HTTP_SIGNS))
        or HTTP_DENIED_CODE.search(text)
    ):
        return ""
    return S3 if path.startswith("/vsis3/") or "aws" in text else HTTP


def open_dataset(path: str):
    """gdal.Open that raises AccessDeniedError or RuntimeError on failure."""
    gdal.ErrorReset()
    try:
        dataset = gdal.Open(path)
        message = gdal.GetLastErrorMsg()
    except RuntimeError as exc:  # with gdal.UseExceptions()
        dataset, message = None, str(exc)
    if dataset is not None:
        return dataset
    kind = denied_kind(path, message)
    if kind:
        raise AccessDeniedError(kind, path)
    raise RuntimeError(
        QCoreApplication.translate("EmiSTAC", "Could not open {path}").format(path=path)
    )
