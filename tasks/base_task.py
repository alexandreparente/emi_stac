# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import traceback
from typing import Any

from qgis.core import QgsApplication, QgsFeedback, QgsTask
from qgis.PyQt.QtCore import QObject, pyqtSignal

from emi_stac.utils.logging import log_error
from emi_stac.utils.network import CanceledError, StacError


class BaseTask(QgsTask):
    """Runs execute() in the background; reports through `done` (main thread)."""

    done = pyqtSignal(object)

    def __init__(self, description: str, generation: int = 0) -> None:
        super().__init__(description, QgsTask.Flag.CanCancel)
        self.generation = generation
        self.feedback = QgsFeedback()
        self.feedback.progressChanged.connect(self.setProgress)
        self.result: Any = None
        self.error = ""

    def execute(self) -> Any:
        raise NotImplementedError

    def run(self) -> bool:
        try:
            self.result = self.execute()
        except CanceledError:
            return False
        except StacError as exc:
            self.error = str(exc)
            return False
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc) or exc.__class__.__name__
            log_error(traceback.format_exc())
            return False
        return not self.isCanceled()

    def cancel(self) -> None:
        self.feedback.cancel()
        super().cancel()

    @property
    def was_canceled(self) -> bool:
        return self.isCanceled() or self.feedback.isCanceled()

    def on_finished(self, result: bool) -> None:  # noqa: FBT001
        """Main-thread work before `done`, e.g. creating the layer."""

    def finished(self, result: bool) -> None:  # noqa: FBT001
        try:
            self.on_finished(result)
        except Exception as exc:  # noqa: BLE001
            # An exception escaping finished() aborts QGIS.
            self.error = self.error or str(exc) or exc.__class__.__name__
            log_error(traceback.format_exc())
        self.done.emit(self)


class TaskRegistry(QObject):
    """Keeps Python references to running tasks until they finish."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._tasks: set[QgsTask] = set()

    def start(self, task: QgsTask) -> QgsTask:
        self._tasks.add(task)
        task.taskCompleted.connect(lambda t=task: self._tasks.discard(t))
        task.taskTerminated.connect(lambda t=task: self._tasks.discard(t))
        QgsApplication.taskManager().addTask(task)
        return task

    def cancel_all(self) -> None:
        for task in list(self._tasks):
            task.cancel()

    @property
    def count(self) -> int:
        return len(self._tasks)
