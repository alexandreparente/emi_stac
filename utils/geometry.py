# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-2.0-or-later

import json

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsGeometry,
    QgsJsonUtils,
    QgsProject,
    QgsRectangle,
)

WGS84 = QgsCoordinateReferenceSystem("EPSG:4326")
MAX_VERTICES = 500


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def to_wgs84_transform(
    crs: QgsCoordinateReferenceSystem, project: QgsProject | None = None
) -> QgsCoordinateTransform:
    return QgsCoordinateTransform(crs, WGS84, project or QgsProject.instance())


def extent_to_bbox(
    extent: QgsRectangle,
    crs: QgsCoordinateReferenceSystem,
    project: QgsProject | None = None,
) -> list[float]:
    """STAC bbox in EPSG:4326; west > east when crossing the antimeridian."""
    if crs.isValid() and crs != WGS84:
        transform = to_wgs84_transform(crs, project)
        extent = transform.transformBoundingBox(
            extent, Qgis.TransformDirection.Forward, True
        )
    west = _clamp(extent.xMinimum(), -180.0, 180.0)
    east = _clamp(extent.xMaximum(), -180.0, 180.0)
    south = _clamp(extent.yMinimum(), -90.0, 90.0)
    north = _clamp(extent.yMaximum(), -90.0, 90.0)
    return [round(v, 7) for v in (west, south, east, north)]


def split_antimeridian_bbox(bbox: list[float]) -> list[list[float]]:
    west, south, east, north = bbox
    if west <= east:
        return [bbox]
    return [[west, south, 180.0, north], [-180.0, south, east, north]]


def bbox_to_geometry(bbox: list[float]) -> QgsGeometry:
    parts = split_antimeridian_bbox(bbox)
    geoms = [QgsGeometry.fromRect(QgsRectangle(*p)) for p in parts]
    return QgsGeometry.unaryUnion(geoms) if len(geoms) > 1 else geoms[0]


def vertex_count(geometry: QgsGeometry) -> int:
    return geometry.constGet().nCoordinates() if not geometry.isNull() else 0


def simplified(geometry: QgsGeometry, max_vertices: int = MAX_VERTICES) -> QgsGeometry:
    """Simplify until the vertex count fits a reasonable request size."""
    if vertex_count(geometry) <= max_vertices:
        return geometry
    box = geometry.boundingBox()
    tolerance = max(box.width(), box.height()) / 1000.0 or 1e-6
    result = geometry
    for _ in range(12):
        candidate = geometry.simplify(tolerance)
        if not candidate.isNull() and not candidate.isEmpty():
            result = candidate
            if vertex_count(result) <= max_vertices:
                break
        tolerance *= 2
    return result


def geometries_to_geojson(
    geometries: list[QgsGeometry],
    crs: QgsCoordinateReferenceSystem,
    project: QgsProject | None = None,
) -> dict | None:
    """Union of geometries as simplified GeoJSON in EPSG:4326."""
    valid = [QgsGeometry(g) for g in geometries if g and not g.isEmpty()]
    if not valid:
        return None
    geometry = QgsGeometry.unaryUnion(valid) if len(valid) > 1 else valid[0]
    if crs.isValid() and crs != WGS84:
        geometry.transform(to_wgs84_transform(crs, project))
    geometry = simplified(geometry.makeValid())
    return json.loads(geometry.asJson(7))


def geojson_to_geometry(data: dict | None) -> QgsGeometry:
    if not data:
        return QgsGeometry()
    features = QgsJsonUtils.stringToFeatureList(
        json.dumps({"type": "Feature", "geometry": data, "properties": {}})
    )
    return features[0].geometry() if features else QgsGeometry()
