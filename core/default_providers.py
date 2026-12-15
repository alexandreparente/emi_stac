# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-2.0-or-later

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


def add_missing_providers() -> list[str]:
    """Add the providers with no connection of the same name or URL.

    Existing connections are never changed. Returns the names added.
    """
    names = set(QgsStacConnection.connectionList())
    urls = {normalized_url(QgsStacConnection.connection(n).url) for n in names}
    added = []
    for name, url in DEFAULT_PROVIDERS:
        if name in names or normalized_url(url) in urls:
            continue
        data = QgsStacConnection.Data()
        data.url = url
        QgsStacConnection.addConnection(name, data)
        added.append(name)
    return added


def register_providers_once() -> list[str]:
    """First load only: a provider the user deletes later does not come back."""
    if settings.default_providers_registered():
        return []
    added = add_missing_providers()
    settings.set_default_providers_registered()
    return added
