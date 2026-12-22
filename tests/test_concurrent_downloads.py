# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import pytest
from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QObject, pyqtSignal

from emi_stac.core import download_service
from emi_stac.core.download_service import DownloadManager, DownloadRequest
from emi_stac.ui.settings_dialog import SettingsDialog
from emi_stac.utils import settings
from emi_stac.utils.authentication import ConnectionAuth

KEY = settings.PREFIX + "download/maxConcurrent"


@pytest.fixture(autouse=True)
def clean_setting():
    QgsSettings().remove(KEY)
    yield
    QgsSettings().remove(KEY)


class IdleJob(QObject):
    progress = pyqtSignal(object, object)
    finished = pyqtSignal(object)

    def __init__(self, _request, _timeout, parent) -> None:
        super().__init__(parent)

    def start(self) -> None:
        pass


def test_raising_the_limit_starts_queued_downloads(monkeypatch, tmp_path):
    monkeypatch.setattr(download_service, "DownloadJob", IdleJob)
    manager = DownloadManager(max_concurrent=1)
    started = []
    manager.started.connect(lambda r: started.append(r.destination.name))
    for name in "abcd":
        manager.enqueue(
            DownloadRequest(
                url=f"https://example.org/{name}",
                destination=tmp_path / name,
                auth=ConnectionAuth(),
            )
        )
    assert started == ["a"]
    manager.set_max_concurrent(3)
    assert started == ["a", "b", "c"]
    manager.set_max_concurrent(1)
    assert len(manager._running) == 3


def test_option_is_saved_and_restored():
    dialog = SettingsDialog()
    assert dialog.downloads_spin.value() == settings.DEFAULT_CONCURRENT_DOWNLOADS
    dialog.downloads_spin.setValue(4)
    dialog.save()
    assert settings.max_concurrent_downloads() == 4
    dialog.restore_defaults()
    assert dialog.downloads_spin.value() == settings.DEFAULT_CONCURRENT_DOWNLOADS


@pytest.mark.parametrize(
    ("saved", "used"), [(0, 1), (50, settings.MAX_CONCURRENT_DOWNLOADS)]
)
def test_limit_stays_in_range(saved, used):
    settings.set_max_concurrent_downloads(saved)
    assert settings.max_concurrent_downloads() == used
