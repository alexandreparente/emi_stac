# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Read-only adapter over the STAC connections stored by QGIS."""

from dataclasses import dataclass, field

from qgis.core import QgsStacConnection

from emi_stac.utils.authentication import ConnectionAuth


@dataclass(frozen=True)
class ConnectionInfo:
    name: str
    url: str
    auth: ConnectionAuth = field(default_factory=ConnectionAuth)


def connection_names() -> list[str]:
    return sorted(QgsStacConnection.connectionList(), key=str.lower)


def selected_connection() -> str:
    return QgsStacConnection.selectedConnection()


def set_selected_connection(name: str) -> None:
    QgsStacConnection.setSelectedConnection(name)


def connection_info(name: str) -> ConnectionInfo | None:
    """Current connection data, read from QGIS every time it is needed."""
    if not name or name not in QgsStacConnection.connectionList():
        return None
    data = QgsStacConnection.connection(name)
    headers = data.httpHeaders.headers() if data.httpHeaders else {}
    return ConnectionInfo(
        name=name,
        url=data.url.strip(),
        auth=ConnectionAuth(
            auth_cfg=data.authCfg or "",
            username=data.username or "",
            password=data.password or "",
            headers={k: str(v) for k, v in headers.items() if v not in (None, "")},
        ),
    )
