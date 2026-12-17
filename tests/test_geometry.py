# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from qgis.core import QgsCoordinateReferenceSystem, QgsGeometry, QgsRectangle

from emi_stac.utils.geometry import (
    extent_to_bbox,
    geometries_to_geojson,
    split_antimeridian_bbox,
    vertex_count,
)


def test_wgs84_passthrough():
    bbox = extent_to_bbox(
        QgsRectangle(-46, -24, -45, -23), QgsCoordinateReferenceSystem("EPSG:4326")
    )
    assert bbox == [-46, -24, -45, -23]


def test_projected_extent():
    rect = QgsRectangle(-5120000, -2750000, -5010000, -2630000)
    bbox = extent_to_bbox(rect, QgsCoordinateReferenceSystem("EPSG:3857"))
    assert -46.1 < bbox[0] < -45.9
    assert bbox[0] < bbox[2]
    assert bbox[1] < bbox[3]


def test_antimeridian_split():
    parts = split_antimeridian_bbox([170, -10, -170, 10])
    assert parts == [[170, -10, 180.0, 10], [-180.0, -10, -170, 10]]


def test_simplified_geojson():
    circle = QgsGeometry.fromPointXY(QgsGeometry.fromWkt("POINT(-45 -23)").asPoint())
    big = circle.buffer(1, 2000)
    geojson = geometries_to_geojson([big], QgsCoordinateReferenceSystem("EPSG:4326"))
    assert geojson["type"] in ("Polygon", "MultiPolygon")
    assert vertex_count(QgsGeometry.fromWkt(big.asWkt())) > 500
    assert len(geojson["coordinates"][0]) <= 501
