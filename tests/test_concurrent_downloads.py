# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import time

import pytest
from qgis.core import QgsApplication, QgsSettings, QgsTask
from qgis.PyQt.QtCore import QObject, pyqtSignal
from qgis.PyQt.QtWidgets import QPushButton
from qgis.testing.mocked import get_iface

from emi_stac.core import download_service
from emi_stac.core.download_service import (
    DownloadManager,
    DownloadRequest,
    DownloadResult,
    DownloadStatus,
)
from emi_stac.tasks.download_task import start_download_task
from emi_stac.ui.dock_widget import EmiStacDock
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


def _request(folder, name):
    return DownloadRequest(f"https://example.org/{name}", folder / name)


def _wait(condition, timeout_s=10):
    deadline = time.time() + timeout_s
    while not condition() and time.time() < deadline:
        QgsApplication.processEvents()
        time.sleep(0.02)
    return condition()


def test_waiting_downloads_leave_room_for_other_tasks(tmp_path):
    pool = QgsApplication.taskManager().threadPool()
    count = pool.maxThreadCount() + 2
    jobs = [IdleJob(None, 0, None) for _ in range(count)]
    for number, job in enumerate(jobs):
        job.request = _request(tmp_path, str(number))
    tasks = [start_download_task(job) for job in jobs]
    running = QgsTask.TaskStatus.Running
    assert _wait(lambda: all(t.status() == running for t in tasks))
    other = QgsTask.fromFunction("other", lambda _task: True)
    QgsApplication.taskManager().addTask(other)
    assert _wait(lambda: other.status() == QgsTask.TaskStatus.Complete)
    for job in jobs:
        job.finished.emit(DownloadResult(job.request, DownloadStatus.DONE))
    # The manager deletes the finished tasks.
    assert _wait(lambda: not QgsApplication.taskManager().activeTasks())
    assert _wait(lambda: pool.activeThreadCount() == 0)


def test_cancel_all_reaches_the_queue(monkeypatch, tmp_path):
    class CancelableJob(IdleJob):
        def __init__(self, request, timeout, parent) -> None:
            super().__init__(request, timeout, parent)
            self.request = request

        def cancel(self) -> None:
            self.finished.emit(DownloadResult(self.request, DownloadStatus.CANCELED))

    monkeypatch.setattr(download_service, "DownloadJob", CancelableJob)
    dock = EmiStacDock(get_iface())
    manager = dock.downloads
    monkeypatch.setattr(manager, "_task_factory", None)
    manager.set_max_concurrent(1)
    started, finished = [], []
    manager.started.connect(started.append)
    manager.finished.connect(finished.append)
    requests = [_request(tmp_path, name) for name in "abc"]
    for request in requests:
        manager.enqueue(request)
    dock._show_downloads()
    card = dock.notice.cards[-1]
    assert card.text.text().endswith("3")
    manager._running[requests[0].key].finished.emit(
        DownloadResult(requests[0], DownloadStatus.CANCELED)
    )
    assert card.text.text().endswith("2")
    button = next(b for b in card.findChildren(QPushButton) if b.text() == "Cancel all")
    button.click()
    assert len(started) == 2
    assert len(finished) == 3
    assert manager.active_count == 0
    assert card not in dock.notice.cards
    dock.shutdown()
    dock.deleteLater()
