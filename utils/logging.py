# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import re

from qgis.core import Qgis, QgsMessageLog

TAG = "EmiSTAC"

_SECRET_QUERY = re.compile(
    r"([?&](?:sig|signature|token|x-amz-signature|x-amz-credential|"
    r"x-amz-security-token|se|st|skoid|sktid|skt|ske|sks|skv|api_key|apikey|"
    r"access_token|key)=)[^&\s]+",
    re.IGNORECASE,
)
_AUTH_HEADER = re.compile(r"(authorization\s*[:=]\s*)(\S+\s+)?\S+", re.IGNORECASE)
_USERINFO = re.compile(r"(\w+://)[^/@\s]+@")


def mask_secrets(text: str) -> str:
    text = _SECRET_QUERY.sub(r"\1***", text)
    text = _AUTH_HEADER.sub(r"\1***", text)
    return _USERINFO.sub(r"\1***@", text)


def log(message: str, level: Qgis.MessageLevel = Qgis.MessageLevel.Info) -> None:
    QgsMessageLog.logMessage(mask_secrets(message), TAG, level)


def log_warning(message: str) -> None:
    log(message, Qgis.MessageLevel.Warning)


def log_error(message: str) -> None:
    log(message, Qgis.MessageLevel.Critical)
