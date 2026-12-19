# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Asset downloader over QgsNetworkAccessManager, written to disk in chunks.

s3:// assets are copied with GDAL instead, which signs the requests with the
AWS options (AWS_ACCESS_KEY_ID...).
"""

import hashlib
import os
import shutil
import threading
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from osgeo import gdal
from qgis.core import QgsNetworkAccessManager
from qgis.PyQt.QtCore import (
    QCoreApplication,
    QFile,
    QIODevice,
    QObject,
    QTimer,
    QUrl,
    pyqtSignal,
)
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

from emi_stac.core import access
from emi_stac.core.access import denied_kind
from emi_stac.utils.authentication import (
    ConnectionAuth,
    apply_request_auth,
    same_host,
)
from emi_stac.utils.logging import log, log_warning
from emi_stac.utils.network import http_error_message

REDIRECT_CODES = (301, 302, 303, 307, 308)
HTTP_ERROR = 400
MAX_REDIRECTS = 5
VARINT_CONTINUE = 0x80
VARINT_MASK = 0x7F
S3_CHUNK = 4 * 1024 * 1024
MULTIHASH_ALGORITHMS = {
    0x11: "sha1",
    0x12: "sha256",
    0x13: "sha512",
    0x14: "sha3_512",
    0x16: "sha3_256",
    0xD5: "md5",
    0xB220: "blake2b",
}


class DownloadStatus(Enum):
    DONE = "done"
    FAILED = "failed"
    CANCELED = "canceled"


@dataclass
class DownloadRequest:
    url: str
    destination: Path
    auth: ConnectionAuth = field(default_factory=ConnectionAuth)
    expected_size: int | None = None
    checksum: str = ""
    label: str = ""

    @property
    def key(self) -> str:
        return str(self.destination)


@dataclass
class DownloadResult:
    request: DownloadRequest
    status: DownloadStatus
    error: str = ""
    # access.S3 or access.HTTP when the provider asked for credentials.
    denied: str = ""

    @property
    def ok(self) -> bool:
        return self.status == DownloadStatus.DONE


def _read_varint(data: bytes, pos: int) -> tuple[int, int]:
    value, shift = 0, 0
    while pos < len(data):
        byte = data[pos]
        value |= (byte & VARINT_MASK) << shift
        pos += 1
        if not byte & VARINT_CONTINUE:
            return value, pos
        shift += 7
    raise ValueError


def parse_multihash(checksum: str) -> tuple[str, bytes] | None:
    """(hashlib name, digest) from a file:checksum multihash, if supported."""
    try:
        data = bytes.fromhex(checksum)
        code, pos = _read_varint(data, 0)
        length, pos = _read_varint(data, pos)
    except ValueError:
        return None
    algorithm = MULTIHASH_ALGORITHMS.get(code)
    digest = data[pos:]
    if algorithm is None or len(digest) != length:
        return None
    return algorithm, digest


def _new_hasher(algorithm: str, digest_size: int):
    if algorithm == "blake2b":
        return hashlib.blake2b(digest_size=digest_size)
    return hashlib.new(algorithm)


class DownloadJob(QObject):
    """One asset download; must live in the main thread."""

    progress = pyqtSignal(object, object)
    finished = pyqtSignal(object)

    def __init__(
        self,
        request: DownloadRequest,
        inactivity_timeout_s: int = 60,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.request = request
        self._reply: QNetworkReply | None = None
        self._file: QFile | None = None
        self._hasher = None
        self._expected_digest = b""
        self._redirects = 0
        self._send_auth = True
        self._abort_reason: DownloadStatus | None = None
        self._abort_error = ""
        self._received = 0
        self._denied = ""
        self._done = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(max(1, inactivity_timeout_s) * 1000)
        self._timer.timeout.connect(self._on_inactivity)

    @property
    def part_path(self) -> Path:
        return self.request.destination.with_name(
            self.request.destination.name + ".part"
        )

    def start(self) -> None:
        destination = self.request.destination
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._finish(DownloadStatus.FAILED, str(exc))
            return
        size = self.request.expected_size
        if size and shutil.disk_usage(destination.parent).free < size:
            self._finish(
                DownloadStatus.FAILED,
                QCoreApplication.translate("EmiSTAC", "Not enough disk space."),
            )
            return
        self._file = QFile(str(self.part_path))
        mode = QIODevice.OpenModeFlag.WriteOnly | QIODevice.OpenModeFlag.Truncate
        if not self._file.open(mode):
            self._finish(DownloadStatus.FAILED, self._file.errorString())
            return
        self._reset_hasher()
        self._send(self.request.url)

    def cancel(self) -> None:
        self._abort(DownloadStatus.CANCELED, "")

    def _reset_hasher(self) -> None:
        parsed = (
            parse_multihash(self.request.checksum) if self.request.checksum else None
        )
        if parsed:
            algorithm, self._expected_digest = parsed
            self._hasher = _new_hasher(algorithm, len(self._expected_digest))
        else:
            self._hasher = None

    def _send(self, url: str) -> None:
        request = QNetworkRequest(QUrl(url))
        # Redirects are followed by hand to drop credentials on host change.
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.ManualRedirectPolicy,
        )
        if self._send_auth:
            request = apply_request_auth(request, self.request.auth)
        self._reply = QgsNetworkAccessManager.instance().get(request)
        self._reply.readyRead.connect(self._on_ready_read)
        self._reply.downloadProgress.connect(self._on_progress)
        self._reply.finished.connect(self._on_finished)
        self._timer.start()
        log(f"Download {url}")

    def _status(self) -> int:
        if self._reply is None:
            return 0
        value = self._reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        return int(value) if value else 0

    def _on_ready_read(self) -> None:
        self._timer.start()
        if self._reply is None or self._file is None:
            return
        data = self._reply.readAll()
        if self._status() in REDIRECT_CODES:
            return
        chunk = bytes(data)
        if self._file.write(data) != len(chunk):
            self._abort(
                DownloadStatus.FAILED,
                QCoreApplication.translate(
                    "EmiSTAC", "Could not write the file (disk full?): {error}"
                ).format(error=self._file.errorString()),
            )
            return
        self._received += len(chunk)
        if self._hasher is not None:
            self._hasher.update(chunk)

    def _on_progress(self, received: int, total: int) -> None:
        self._timer.start()
        if self._status() in REDIRECT_CODES:
            return
        if total <= 0 and self.request.expected_size:
            total = self.request.expected_size
        self.progress.emit(received, total)

    def _on_inactivity(self) -> None:
        self._abort(
            DownloadStatus.FAILED,
            QCoreApplication.translate(
                "EmiSTAC", "Download timed out (no data received)."
            ),
        )

    def _abort(self, status: DownloadStatus, error: str) -> None:
        if self._done or self._abort_reason is not None:
            return
        self._abort_reason, self._abort_error = status, error
        if self._reply is not None:
            self._reply.abort()
        else:
            self._finish(status, error)

    def _on_finished(self) -> None:
        self._timer.stop()
        reply = self._reply
        if reply is None:
            return
        self._reply = None
        reply.deleteLater()
        if self._abort_reason is not None:
            self._finish(self._abort_reason, self._abort_error)
            return
        status = int(
            reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0
        )
        if status in REDIRECT_CODES:
            self._follow_redirect(reply)
            return
        if reply.error() != QNetworkReply.NetworkError.NoError or status >= HTTP_ERROR:
            message = http_error_message(status) if status else reply.errorString()
            self._denied = access.HTTP if status in access.HTTP_DENIED else ""
            self._finish(DownloadStatus.FAILED, message)
            return
        self._complete()

    def _follow_redirect(self, reply: QNetworkReply) -> None:
        location = reply.header(QNetworkRequest.KnownHeaders.LocationHeader)
        if not location:
            raw = bytes(reply.rawHeader(b"Location")).decode("utf-8", "replace")
            location = QUrl(raw) if raw else None
        self._redirects += 1
        if not location or self._redirects > MAX_REDIRECTS:
            self._finish(
                DownloadStatus.FAILED,
                QCoreApplication.translate("EmiSTAC", "Too many redirects."),
            )
            return
        target = reply.url().resolved(QUrl(location)).toString()
        # Pre-signed S3/Azure URLs reject extra credentials.
        self._send_auth = self._send_auth and same_host(target, self.request.url)
        self._file.resize(0)
        self._file.seek(0)
        self._received = 0
        self._reset_hasher()
        self._send(target)

    def _complete(self) -> None:
        self._file.flush()
        self._file.close()
        expected = self.request.expected_size
        if expected is not None and self._received != expected:
            self._finish(
                DownloadStatus.FAILED,
                QCoreApplication.translate(
                    "EmiSTAC",
                    "Size mismatch: expected {expected} bytes, got {received}.",
                ).format(expected=expected, received=self._received),
            )
            return
        if self._hasher is not None and self._hasher.digest() != self._expected_digest:
            self._finish(
                DownloadStatus.FAILED,
                QCoreApplication.translate("EmiSTAC", "Checksum mismatch."),
            )
            return
        try:
            os.replace(self.part_path, self.request.destination)
        except OSError as exc:
            self._finish(DownloadStatus.FAILED, str(exc))
            return
        self._finish(DownloadStatus.DONE, "")

    def _finish(self, status: DownloadStatus, error: str) -> None:
        if self._done:
            return
        self._done = True
        self._timer.stop()
        if self._file is not None and self._file.isOpen():
            self._file.close()
        if status != DownloadStatus.DONE:
            try:
                self.part_path.unlink(missing_ok=True)
            except OSError:
                log_warning(f"Could not remove {self.part_path}")
        if error:
            log_warning(f"{self.request.label or self.request.url}: {error}")
        self.finished.emit(DownloadResult(self.request, status, error, self._denied))


class S3DownloadJob(QObject):
    """Copies an s3:// asset with GDAL in a worker thread.

    Same signals as DownloadJob; they reach the main thread queued.
    """

    progress = pyqtSignal(object, object)
    finished = pyqtSignal(object)

    def __init__(self, request: DownloadRequest, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.request = request
        self._canceled = threading.Event()

    @property
    def part_path(self) -> Path:
        return self.request.destination.with_name(
            self.request.destination.name + ".part"
        )

    @property
    def path(self) -> str:
        return "/vsis3/" + self.request.url.removeprefix("s3://")

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def cancel(self) -> None:
        self._canceled.set()

    def _run(self) -> None:
        log(f"Download {self.request.url}")
        try:
            status, error, denied = self._copy()
        except OSError as exc:
            status, error, denied = DownloadStatus.FAILED, str(exc), ""
        if status == DownloadStatus.DONE:
            try:
                os.replace(self.part_path, self.request.destination)
            except OSError as exc:
                status, error = DownloadStatus.FAILED, str(exc)
        if status != DownloadStatus.DONE:
            self.part_path.unlink(missing_ok=True)
        if error:
            log_warning(f"{self.request.label or self.request.url}: {error}")
        self.finished.emit(DownloadResult(self.request, status, error, denied))

    def _open(self):
        gdal.ErrorReset()
        handle = gdal.VSIFOpenExL(self.path, "rb", True)
        return handle, gdal.GetLastErrorMsg()

    def _copy(self) -> tuple[DownloadStatus, str, str]:
        handle, message = self._open()
        unsigned = handle is None
        if unsigned:
            # Public buckets are read unsigned when no credentials are set.
            gdal.SetThreadLocalConfigOption("AWS_NO_SIGN_REQUEST", "YES")
            handle, message = self._open()
        try:
            if handle is None:
                return (
                    DownloadStatus.FAILED,
                    message
                    or QCoreApplication.translate(
                        "EmiSTAC", "Could not open {path}"
                    ).format(path=self.request.url),
                    denied_kind(self.path, message),
                )
            return self._write(handle)
        finally:
            if handle is not None:
                gdal.VSIFCloseL(handle)
            if unsigned:
                gdal.SetThreadLocalConfigOption("AWS_NO_SIGN_REQUEST", None)

    def _write(self, handle) -> tuple[DownloadStatus, str, str]:
        stat = gdal.VSIStatL(self.path)
        total = self.request.expected_size or (stat.size if stat is not None else 0)
        folder = self.request.destination.parent
        folder.mkdir(parents=True, exist_ok=True)
        if total and shutil.disk_usage(folder).free < total:
            return (
                DownloadStatus.FAILED,
                QCoreApplication.translate("EmiSTAC", "Not enough disk space."),
                "",
            )
        parsed = (
            parse_multihash(self.request.checksum) if self.request.checksum else None
        )
        hasher = _new_hasher(parsed[0], len(parsed[1])) if parsed else None
        received = 0
        with self.part_path.open("wb") as part:
            while True:
                if self._canceled.is_set():
                    return DownloadStatus.CANCELED, "", ""
                chunk = gdal.VSIFReadL(1, S3_CHUNK, handle)
                if not chunk:
                    break
                part.write(chunk)
                received += len(chunk)
                if hasher is not None:
                    hasher.update(chunk)
                self.progress.emit(received, total)
        if total and received != total:
            return (
                DownloadStatus.FAILED,
                QCoreApplication.translate(
                    "EmiSTAC",
                    "Size mismatch: expected {expected} bytes, got {received}.",
                ).format(expected=total, received=received),
                "",
            )
        if hasher is not None and hasher.digest() != parsed[1]:
            return (
                DownloadStatus.FAILED,
                QCoreApplication.translate("EmiSTAC", "Checksum mismatch."),
                "",
            )
        return DownloadStatus.DONE, "", ""


class DownloadManager(QObject):
    """Queue with limited concurrency and no duplicate destinations."""

    started = pyqtSignal(object)
    progress = pyqtSignal(object, object, object)
    finished = pyqtSignal(object)

    def __init__(
        self,
        max_concurrent: int = 2,
        inactivity_timeout_s: int = 60,
        task_factory=None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.max_concurrent = max(1, max_concurrent)
        self.inactivity_timeout_s = inactivity_timeout_s
        self._task_factory = task_factory
        self._queue: list[DownloadRequest] = []
        self._running: dict[str, DownloadJob | S3DownloadJob] = {}
        self._tasks: dict[str, object] = {}

    def is_active(self, key: str) -> bool:
        return key in self._running or any(r.key == key for r in self._queue)

    def enqueue(self, request: DownloadRequest) -> bool:
        if self.is_active(request.key):
            return False
        self._queue.append(request)
        self._pump()
        return True

    def cancel(self, key: str) -> None:
        self._queue = [r for r in self._queue if r.key != key]
        job = self._running.get(key)
        if job is not None:
            job.cancel()

    def cancel_all(self) -> None:
        self._queue.clear()
        for job in list(self._running.values()):
            job.cancel()

    def _pump(self) -> None:
        while self._queue and len(self._running) < self.max_concurrent:
            request = self._queue.pop(0)
            job = (
                S3DownloadJob(request, self)
                if request.url.startswith("s3://")
                else DownloadJob(request, self.inactivity_timeout_s, self)
            )
            self._running[request.key] = job
            job.progress.connect(
                lambda r, t, key=request.key: self.progress.emit(key, r, t)
            )
            job.finished.connect(self._on_job_finished)
            if self._task_factory is not None:
                self._tasks[request.key] = self._task_factory(job)
            self.started.emit(request)
            job.start()

    def _on_job_finished(self, result: DownloadResult) -> None:
        job = self._running.pop(result.request.key, None)
        self._tasks.pop(result.request.key, None)
        if job is not None:
            job.deleteLater()
        self.finished.emit(result)
        self._pump()
