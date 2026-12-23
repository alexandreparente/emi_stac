# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Optional URL signing adapters (e.g. Microsoft Planetary Computer SAS)."""

import threading
import time
from urllib.parse import parse_qs, urlsplit

from qgis.core import QgsFeedback
from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.models.item import Item, parse_datetime
from emi_stac.utils.authentication import ConnectionAuth
from emi_stac.utils.network import StacError, request_json

PC_HOST = "planetarycomputer.microsoft.com"
PC_SAS_URL = "https://planetarycomputer.microsoft.com/api/sas/v1/token/{}/{}"
BLOB_SUFFIX = ".blob.core.windows.net"
TOKEN_MARGIN_S = 300
DEFAULT_TOKEN_TTL_S = 3600


class UrlSigner:
    name = ""

    def applies_to(self, catalog_url: str) -> bool:
        raise NotImplementedError

    def sign_href(self, href: str, feedback: QgsFeedback | None = None) -> str:
        raise NotImplementedError

    def needs_refresh(self, href: str) -> bool:  # noqa: ARG002
        """Whether a signed href has expired, or is about to."""
        return False

    def refresh_href(self, href: str, feedback: QgsFeedback | None = None) -> str:
        """The href signed again when it needs it."""
        if not self.needs_refresh(href):
            return href
        return self.sign_href(href.split("?", 1)[0], feedback)

    def sign_items(
        self, items: list[Item], feedback: QgsFeedback | None = None
    ) -> None:
        for item in items:
            for asset in item.assets.values():
                asset.href = self.sign_href(asset.href, feedback)


class PlanetaryComputerSigner(UrlSigner):
    name = "Microsoft Planetary Computer"

    def __init__(self) -> None:
        self._tokens: dict[tuple[str, str], tuple[str, float]] = {}
        self._lock = threading.Lock()

    def applies_to(self, catalog_url: str) -> bool:
        return (urlsplit(catalog_url).hostname or "").endswith(PC_HOST)

    def _token(self, account: str, container: str, feedback: QgsFeedback | None) -> str:
        key = (account, container)
        with self._lock:
            cached = self._tokens.get(key)
        if cached and cached[1] - TOKEN_MARGIN_S > time.time():
            return cached[0]
        # The SAS endpoint is public; connection credentials are not sent there.
        data = request_json(
            PC_SAS_URL.format(account, container), ConnectionAuth(), feedback=feedback
        )
        token = str((data or {}).get("token") or "")
        if not token:
            message = QCoreApplication.translate(
                "EmiSTAC", "Planetary Computer did not return a SAS token."
            )
            raise StacError(message)
        expiry = parse_datetime(data.get("msft:expiry"))
        expires = expiry.timestamp() if expiry else time.time() + DEFAULT_TOKEN_TTL_S
        with self._lock:
            self._tokens[key] = (token, expires)
        return token

    def needs_refresh(self, href: str) -> bool:
        parts = urlsplit(href)
        if not (parts.hostname or "").endswith(BLOB_SUFFIX) or "sig=" not in (
            parts.query
        ):
            return False
        expiry = parse_datetime(parse_qs(parts.query).get("se", [""])[0])
        return expiry is not None and expiry.timestamp() - TOKEN_MARGIN_S < time.time()

    def sign_href(self, href: str, feedback: QgsFeedback | None = None) -> str:
        parts = urlsplit(href)
        host = parts.hostname or ""
        if not host.endswith(BLOB_SUFFIX) or "sig=" in parts.query:
            return href
        account = host[: -len(BLOB_SUFFIX)]
        container = parts.path.lstrip("/").split("/", 1)[0]
        if not container:
            return href
        token = self._token(account, container, feedback)
        separator = "&" if parts.query else "?"
        return f"{href}{separator}{token}"


_SIGNERS: list[UrlSigner] = [PlanetaryComputerSigner()]


def signer_for(catalog_url: str) -> UrlSigner | None:
    return next((s for s in _SIGNERS if s.applies_to(catalog_url)), None)


def needs_refresh(href: str) -> bool:
    return any(s.needs_refresh(href) for s in _SIGNERS)


def refresh_href(href: str, feedback: QgsFeedback | None = None) -> str:
    for signer in _SIGNERS:
        href = signer.refresh_href(href, feedback)
    return href
