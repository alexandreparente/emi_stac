# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import hashlib
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from osgeo import gdal
from qgis.PyQt.QtCore import QEventLoop, QTimer

from emi_stac.core.download_service import (
    DownloadJob,
    DownloadManager,
    DownloadRequest,
    DownloadStatus,
    parse_multihash,
)
from emi_stac.utils.authentication import ConnectionAuth

PAYLOAD = bytes(range(256)) * 4096
SHA256_MULTIHASH = "1220" + hashlib.sha256(PAYLOAD).hexdigest()
SEEN_AUTH: dict[str, str | None] = {}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        SEEN_AUTH[self.path] = self.headers.get("Authorization")
        port = self.server.server_address[1]
        if self.path == "/file":
            self._send(PAYLOAD)
        elif self.path == "/private":
            if self.headers.get("Authorization") != "Basic dTpw":
                self.send_response(401)
                self.end_headers()
                return
            self._send(PAYLOAD)
        elif self.path == "/redirect-other-host":
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{port}/presigned")
            self.end_headers()
        elif self.path == "/presigned":
            if self.headers.get("Authorization"):
                self.send_response(400)
                self.end_headers()
                return
            self._send(PAYLOAD)
        elif self.path == "/slow":
            self.send_response(200)
            self.send_header("Content-Length", str(len(PAYLOAD)))
            self.end_headers()
            self.wfile.write(PAYLOAD[:1000])
            self.wfile.flush()
            time.sleep(4)
        else:
            self.send_response(404)
            self.end_headers()

    def _send(self, data):
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture(scope="module")
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def run_job(job, timeout_ms=15000, on_progress=None):
    loop = QEventLoop()
    results = []
    job.finished.connect(lambda r: (results.append(r), loop.quit()))
    if on_progress:
        job.progress.connect(on_progress)
    QTimer.singleShot(timeout_ms, loop.quit)
    job.start()
    if not results:
        loop.exec()
    assert results, "download did not finish"
    return results[0]


def test_multihash():
    algorithm, digest = parse_multihash(SHA256_MULTIHASH)
    assert algorithm == "sha256"
    assert len(digest) == 32
    assert parse_multihash("zz") is None


def test_download_with_checksum(server, tmp_path):
    dest = tmp_path / "a" / "file.bin"
    progress = []
    request = DownloadRequest(
        f"{server}/file", dest, expected_size=len(PAYLOAD), checksum=SHA256_MULTIHASH
    )
    result = run_job(DownloadJob(request), on_progress=lambda r, _t: progress.append(r))
    assert result.status == DownloadStatus.DONE, result.error
    assert dest.read_bytes() == PAYLOAD
    assert not dest.with_name("file.bin.part").exists()
    assert progress


def test_checksum_mismatch_removes_part(server, tmp_path):
    dest = tmp_path / "bad.bin"
    request = DownloadRequest(f"{server}/file", dest, checksum="1220" + "00" * 32)
    result = run_job(DownloadJob(request))
    assert result.status == DownloadStatus.FAILED
    assert not dest.exists()
    assert not dest.with_name("bad.bin.part").exists()


def test_basic_auth(server, tmp_path):
    auth = ConnectionAuth(username="u", password="p")
    result = run_job(
        DownloadJob(DownloadRequest(f"{server}/private", tmp_path / "p", auth))
    )
    assert result.ok, result.error
    denied = run_job(DownloadJob(DownloadRequest(f"{server}/private", tmp_path / "d")))
    assert denied.status == DownloadStatus.FAILED
    assert "401" in denied.error
    assert denied.denied == "http"


def test_redirect_drops_credentials_on_host_change(server, tmp_path):
    auth = ConnectionAuth(username="u", password="p", headers={"X-Key": "k"})
    request = DownloadRequest(f"{server}/redirect-other-host", tmp_path / "r", auth)
    result = run_job(DownloadJob(request))
    assert result.ok, result.error
    assert SEEN_AUTH["/redirect-other-host"] == "Basic dTpw"
    assert SEEN_AUTH["/presigned"] is None


def test_not_found(server, tmp_path):
    result = run_job(DownloadJob(DownloadRequest(f"{server}/missing", tmp_path / "m")))
    assert result.status == DownloadStatus.FAILED
    assert "404" in result.error


def test_inactivity_timeout(server, tmp_path):
    job = DownloadJob(DownloadRequest(f"{server}/slow", tmp_path / "s"), 1)
    result = run_job(job)
    assert result.status == DownloadStatus.FAILED
    assert not (tmp_path / "s.part").exists()


def test_cancel(server, tmp_path):
    job = DownloadJob(DownloadRequest(f"{server}/slow", tmp_path / "c"), 30)
    QTimer.singleShot(300, job.cancel)
    result = run_job(job)
    assert result.status == DownloadStatus.CANCELED


def test_manager_deduplicates(server, tmp_path):
    manager = DownloadManager(max_concurrent=1)
    done = []
    loop = QEventLoop()

    def finished(result):
        done.append(result)
        if len(done) == 2:
            loop.quit()

    manager.finished.connect(finished)
    first = DownloadRequest(f"{server}/file", tmp_path / "x1")
    assert manager.enqueue(first)
    assert not manager.enqueue(DownloadRequest(f"{server}/file", tmp_path / "x1"))
    assert manager.enqueue(DownloadRequest(f"{server}/file", tmp_path / "x2"))
    QTimer.singleShot(15000, loop.quit)
    loop.exec()
    assert [r.ok for r in done] == [True, True]


def _s3_job(monkeypatch, tmp_path, data=b"", checksum=""):
    from emi_stac.core.download_service import S3DownloadJob

    source = "/vsimem/emistac_s3/a.tif"
    if data:
        gdal.FileFromMemBuffer(source, data)
    monkeypatch.setattr(S3DownloadJob, "path", property(lambda _self: source))
    request = DownloadRequest(
        "s3://bucket/a.tif", tmp_path / "a.tif", checksum=checksum
    )
    return S3DownloadJob(request), request


def test_s3_download_with_gdal(monkeypatch, tmp_path):
    data = bytes(range(256)) * 100
    checksum = "1220" + hashlib.sha256(data).hexdigest()
    job, request = _s3_job(monkeypatch, tmp_path, data, checksum)
    progress = []
    result = run_job(job, on_progress=lambda r, t: progress.append((r, t)))
    gdal.Unlink("/vsimem/emistac_s3/a.tif")
    assert result.ok, result.error
    assert request.destination.read_bytes() == data
    assert progress[-1] == (len(data), len(data))
    assert not job.part_path.exists()


def test_s3_download_refused(monkeypatch, tmp_path):
    from emi_stac.core.download_service import S3DownloadJob

    job, request = _s3_job(monkeypatch, tmp_path)
    refused = "HTTP response code on https://bucket.s3.amazonaws.com/a.tif: 403"
    monkeypatch.setattr(S3DownloadJob, "_open", lambda _self: (None, refused))
    result = run_job(job)
    assert result.status == DownloadStatus.FAILED
    assert result.denied == "s3"
    assert not request.destination.exists()


def test_manager_copies_s3_assets_with_gdal(monkeypatch, tmp_path):
    from emi_stac.core.download_service import S3DownloadJob

    started = []
    monkeypatch.setattr(S3DownloadJob, "start", lambda job: started.append(job))
    manager = DownloadManager()
    manager.enqueue(DownloadRequest("s3://bucket/a.tif", tmp_path / "a.tif"))
    assert len(started) == 1
