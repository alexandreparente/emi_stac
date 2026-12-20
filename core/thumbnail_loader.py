# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""On-demand thumbnails with a bounded queue and an in-memory LRU cache."""

from collections import OrderedDict
from uuid import uuid4

from osgeo import gdal
from qgis.core import QgsNetworkAccessManager
from qgis.PyQt.QtCore import QObject, QSize, Qt, QUrl, pyqtSignal
from qgis.PyQt.QtGui import QImage
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

from emi_stac.utils.authentication import ConnectionAuth, apply_request_auth, same_host

REDIRECT_CODES = (301, 302, 303, 307, 308)
MAX_REDIRECTS = 5


def decode_raster(data: bytes, size: QSize | None = None) -> QImage:
    """Decode an 8-bit raster Qt cannot read (e.g. a GeoTIFF preview) with GDAL."""
    path = f"/vsimem/emistac_thumb_{uuid4().hex}"
    gdal.FileFromMemBuffer(path, data)
    gdal.PushErrorHandler("CPLQuietErrorHandler")
    try:
        dataset = gdal.Open(path)
        if dataset is None or dataset.RasterCount == 0:
            return QImage()
        if dataset.GetRasterBand(1).DataType != gdal.GDT_Byte:
            return QImage()
        width, height = dataset.RasterXSize, dataset.RasterYSize
        if size is not None and (width > size.width() or height > size.height()):
            # Let GDAL downsample (and use internal overviews) while reading.
            scale = min(size.width() / width, size.height() / height)
            width, height = max(1, round(width * scale)), max(1, round(height * scale))
        rgb = dataset.RasterCount >= 3  # noqa: PLR2004
        bands = [1, 2, 3] if rgb else [1]
        depth = len(bands)
        pixels = dataset.ReadRaster(
            buf_xsize=width,
            buf_ysize=height,
            buf_type=gdal.GDT_Byte,
            band_list=bands,
            buf_pixel_space=depth,
            buf_line_space=depth * width,
            buf_band_space=1,
        )
        dataset = None
        if not pixels:
            return QImage()
        fmt = QImage.Format.Format_RGB888 if rgb else QImage.Format.Format_Grayscale8
        # Copy: the QImage must not keep pointing at the Python buffer.
        return QImage(pixels, width, height, depth * width, fmt).copy()
    except RuntimeError:
        return QImage()
    finally:
        gdal.PopErrorHandler()
        gdal.Unlink(path)


class ThumbnailLoader(QObject):
    """Async fetches in the main thread; Qt networking never blocks the UI."""

    loaded = pyqtSignal(str, QImage)
    failed = pyqtSignal(str)

    def __init__(
        self,
        max_concurrent: int = 4,
        cache_size: int = 400,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.max_concurrent = max_concurrent
        self.cache_size = cache_size
        self._cache: OrderedDict[str, QImage] = OrderedDict()
        self._failed: set[str] = set()
        self._queue: list[tuple[str, str, ConnectionAuth, QSize | None]] = []
        self._running: dict[QNetworkReply, tuple] = {}
        self._closed = False

    def cached(self, key: str) -> QImage | None:
        image = self._cache.get(key)
        if image is not None:
            self._cache.move_to_end(key)
        return image

    def has_failed(self, key: str) -> bool:
        return key in self._failed

    def request(
        self, key: str, url: str, auth: ConnectionAuth, size: QSize | None = None
    ) -> None:
        if self._closed or not url or key in self._cache or key in self._failed:
            return
        if any(job[0] == key for job in self._running.values()):
            return
        self._queue = [job for job in self._queue if job[0] != key]
        # Most recent requests (visible rows) go first.
        self._queue.insert(0, (key, url, auth, size))
        self._pump()

    def clear_queue(self) -> None:
        self._queue.clear()

    def close(self) -> None:
        self._closed = True
        self.cancel_all()

    def cancel_all(self) -> None:
        """Abort without callbacks, so a deleted loader is never called back."""
        self._queue.clear()
        running, self._running = self._running, {}
        for reply in running:
            reply.finished.disconnect()
            reply.abort()
            reply.deleteLater()

    def clear_cache(self) -> None:
        self._cache.clear()
        self._failed.clear()

    def _pump(self) -> None:
        while self._queue and len(self._running) < self.max_concurrent:
            key, url, auth, size = self._queue.pop(0)
            self._get(key, url, url, auth, size, 0)

    def _get(self, key, url, origin, auth, size, hops) -> None:
        request = QNetworkRequest(QUrl(url))
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.ManualRedirectPolicy,
        )
        if same_host(url, origin):
            request = apply_request_auth(request, auth)
        reply = QgsNetworkAccessManager.instance().get(request)
        self._running[reply] = (key, origin, auth, size, hops)
        # Bound slot: PyQt drops it automatically if the loader is deleted.
        reply.finished.connect(self._on_reply_finished)

    def _on_reply_finished(self) -> None:
        reply = self.sender()
        if reply is not None:
            self._on_finished(reply)

    def _on_finished(self, reply: QNetworkReply) -> None:
        job = self._running.pop(reply, None)
        if job is None:
            return
        key, origin, auth, size, hops = job
        reply.deleteLater()
        status = int(
            reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0
        )
        location = reply.header(QNetworkRequest.KnownHeaders.LocationHeader)
        if status in REDIRECT_CODES and location and hops < MAX_REDIRECTS:
            target = reply.url().resolved(QUrl(location)).toString()
            self._get(key, target, origin, auth, size, hops + 1)
            return
        image = QImage()
        if reply.error() == QNetworkReply.NetworkError.NoError:
            data = reply.readAll()
            image.loadFromData(data)
            if image.isNull() and not data.isEmpty():
                image = decode_raster(bytes(data), size)
        if image.isNull():
            self._failed.add(key)
            self.failed.emit(key)
        else:
            if size is not None:
                image = image.scaled(
                    size,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            self._cache[key] = image
            while len(self._cache) > self.cache_size:
                self._cache.popitem(last=False)
            self.loaded.emit(key, image)
        self._pump()
