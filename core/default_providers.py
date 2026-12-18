# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Public STAC catalogs offered as QGIS connections."""

from qgis.core import QgsStacConnection
from qgis.PyQt.QtCore import QUrl

from emi_stac.utils import settings

DEFAULT_PROVIDERS = (
    ("Copernicus Data Space", "https://stac.dataspace.copernicus.eu/v1"),
    ("Earth Search", "https://earth-search.aws.element84.com/v1"),
    ("INPE Data Cube", "https://data.inpe.br/bdc/stac/v1"),
    ("Planetary Computer", "https://planetarycomputer.microsoft.com/api/stac/v1"),
)


def normalized_url(url: str) -> str:
    qurl = QUrl(url.strip())
    path = qurl.path().rstrip("/")
    return f"{qurl.scheme().lower()}://{qurl.host().lower()}{path}"


def provider_exists(name: str, url: str) -> bool:
    """A connection with this name or URL is already configured."""
    names = set(QgsStacConnection.connectionList())
    if name in names:
        return True
    target = normalized_url(url)
    return any(
        normalized_url(QgsStacConnection.connection(n).url) == target for n in names
    )


def add_provider(name: str, url: str) -> bool:
    """Add one provider unless it exists; existing connections never change."""
    if provider_exists(name, url):
        return False
    data = QgsStacConnection.Data()
    data.url = url
    QgsStacConnection.addConnection(name, data)
    return True


def add_missing_providers() -> list[str]:
    """Add the providers with no connection of the same name or URL.

    Returns the names added.
    """
    return [name for name, url in DEFAULT_PROVIDERS if add_provider(name, url)]


def register_providers_once() -> list[str]:
    """First load only: a provider the user deletes later does not come back."""
    if settings.default_providers_registered():
        return []
    added = add_missing_providers()
    settings.set_default_providers_registered()
    return added
