# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from osgeo import gdal
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor

from emi_stac.core.thumbnail_loader import decode_raster


def _geotiff(bands: int, data_type=gdal.GDT_Byte) -> bytes:
    path = "/vsimem/emistac_test_thumb.tif"
    dataset = gdal.GetDriverByName("GTiff").Create(
        path, 40, 20, bands, data_type, ["COMPRESS=DEFLATE"]
    )
    for index, value in enumerate((200, 100, 50)[:bands], start=1):
        dataset.GetRasterBand(index).Fill(value)
    dataset = None
    handle = gdal.VSIFOpenL(path, "rb")
    gdal.VSIFSeekL(handle, 0, 2)
    length = gdal.VSIFTellL(handle)
    gdal.VSIFSeekL(handle, 0, 0)
    data = gdal.VSIFReadL(1, length, handle)
    gdal.VSIFCloseL(handle)
    gdal.Unlink(path)
    return bytes(data)


def test_decodes_rgb_geotiff():
    image = decode_raster(_geotiff(3))
    assert (image.width(), image.height()) == (40, 20)
    assert image.pixelColor(5, 5) == QColor(200, 100, 50)


def test_decodes_single_band_and_downsamples():
    image = decode_raster(_geotiff(1), QSize(10, 10))
    assert (image.width(), image.height()) == (10, 5)
    assert image.pixelColor(1, 1) == QColor(200, 200, 200)


def test_rejects_non_byte_and_garbage():
    assert decode_raster(_geotiff(3, gdal.GDT_UInt16)).isNull()
    assert decode_raster(b"<html>not an image</html>").isNull()
