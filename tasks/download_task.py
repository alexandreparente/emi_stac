# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import threading

from qgis.core import QgsApplication, QgsTask
from qgis.PyQt.QtCore import QCoreApplication

from emi_stac.core.download_service import DownloadJob, DownloadResult

POLL_S = 0.25
PERCENT = 100.0


class DownloadTask(QgsTask):
    """Mirrors a DownloadJob in the QGIS task manager (progress and cancel)."""

    def __init__(self, job: DownloadJob) -> None:
        super().__init__(
            QCoreApplication.translate("EmiSTAC", "EmiSTAC: downloading {name}").format(
                name=job.request.label or job.request.destination.name
            ),
            QgsTask.Flag.CanCancel,
        )
        self._job = job
        self._finished = threading.Event()
        self._ok = False
        job.progress.connect(self._on_progress)
        job.finished.connect(self._on_finished)

    def _on_progress(self, received: int, total: int) -> None:
        if total and total > 0:
            self.setProgress(min(PERCENT, received * PERCENT / total))

    def _on_finished(self, result: DownloadResult) -> None:
        self._ok = result.ok
        self._finished.set()

    def run(self) -> bool:
        # The transfer runs elsewhere: while it waits, this thread leaves its
        # place to other tasks, or downloads would hold back searches and layers.
        pool = QgsApplication.taskManager().threadPool()
        pool.releaseThread()
        try:
            while not self._finished.wait(POLL_S):
                if self.isCanceled():
                    return False
            return self._ok
        finally:
            pool.reserveThread()

    def cancel(self) -> None:
        # Called from the main thread (task manager UI), where the job lives.
        self._job.cancel()
        super().cancel()


def start_download_task(job: DownloadJob) -> DownloadTask:
    task = DownloadTask(job)
    QgsApplication.taskManager().addTask(task)
    return task
