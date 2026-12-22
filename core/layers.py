# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Layer URIs, asset loading and the footprint layer. Main thread only."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from osgeo import gdal
from qgis.core import (
    Qgis,
    QgsColorRamp,
    QgsColorRampShader,
    QgsContrastEnhancement,
    QgsFeature,
    QgsField,
    QgsMapLayer,
    QgsMultiBandColorRenderer,
    QgsPointCloudLayer,
    QgsProject,
    QgsRasterLayer,
    QgsRasterShader,
    QgsRasterTransparency,
    QgsReferencedRectangle,
    QgsSettings,
    QgsSettingsTree,
    QgsSingleBandPseudoColorRenderer,
    QgsStyle,
    QgsVectorLayer,
)
from qgis.gui import QgsMapCanvas, QgsRubberBand
from qgis.PyQt.QtCore import QMetaType
from qgis.PyQt.QtGui import QColor

from emi_stac.models.asset import Asset, LayerKind
from emi_stac.models.item import Item
from emi_stac.utils.authentication import ConnectionAuth, register_gdal_credentials
from emi_stac.utils.geometry import (
    WGS84,
    bbox_to_geometry,
    geojson_to_geometry,
)

FOOTPRINT_LAYER_NAME = "EmiSTAC footprints"
STRETCH_SAMPLE = 250000
CUMULATIVE_CUT = (2, 98)
FILL_MIN_UNIQUE = 16
FILL_MIN_VALUES = 20
FILL_MIN_FRACTION = 0.02
BBOX_2D = 4
BBOX_3D = 6
RGB_BANDS = 3


@dataclass
class LayerSource:
    provider: str
    uri: str
    kind: LayerKind


def gdal_path(href: str) -> str:
    """GDAL virtual path for remote hrefs; local paths are kept."""
    if href.startswith(("http://", "https://")):
        return f"/vsicurl/{href}"
    if href.startswith("s3://"):
        return f"/vsis3/{href[5:]}"
    if href.startswith("file://"):
        return href[7:]
    return href


def is_remote(href: str) -> bool:
    return href.startswith(("http://", "https://", "s3://"))


def layer_source(asset: Asset, local_path: str | None = None) -> LayerSource | None:
    kind = asset.layer_kind
    if kind is None:
        return None
    href = local_path or asset.href
    if kind == LayerKind.POINT_CLOUD:
        provider = (
            "copc" if asset.extension == ".copc.laz" or "copc" in asset.mime else "pdal"
        )
        if href.endswith("ept.json"):
            provider = "ept"
        return LayerSource(provider, href, kind)
    provider = "gdal" if kind == LayerKind.RASTER else "ogr"
    return LayerSource(provider, gdal_path(href), kind)


def needs_local_copy(asset: Asset, auth: ConnectionAuth) -> bool:
    """Point cloud providers do not receive the connection credentials."""
    source = layer_source(asset)
    if source is None or not is_remote(asset.href):
        return False
    if source.provider == "pdal":
        return True
    return source.kind == LayerKind.POINT_CLOUD and not auth.is_empty


def create_layer(
    asset: Asset,
    name: str,
    auth: ConnectionAuth,
    local_path: str | None = None,
    limits: list[tuple[float, float]] | None = None,
) -> QgsMapLayer | None:
    """Layer of the asset; with `limits` (from band_limits) a raster skips
    the QGIS stretch sampling and is stretched with them instead (an empty
    list, as for 8-bit images, leaves it unstretched)."""
    source = layer_source(asset, local_path)
    if source is None:
        return None
    if local_path is None and asset.href.startswith(("http://", "https://")):
        register_gdal_credentials(asset.href, auth)
    if source.kind == LayerKind.RASTER and limits is not None:
        layer = open_styled_raster(source.uri, name)
        if layer.isValid() and limits:
            stretch_bands(layer, limits)
    elif source.kind == LayerKind.RASTER:
        layer = QgsRasterLayer(source.uri, name, source.provider)
    elif source.kind == LayerKind.VECTOR:
        layer = QgsVectorLayer(source.uri, name, source.provider)
    else:
        layer = QgsPointCloudLayer(source.uri, name, source.provider)
    return layer if layer.isValid() else None


def add_layer(layer: QgsMapLayer) -> QgsMapLayer:
    return QgsProject.instance().addMapLayer(layer)


LIMITS_KINDS = ("singleBand", "multiBandSingleByte", "multiBandMultiByte")
# QGIS 3 keys; QGIS >= 4.2 keeps them in a settings entry (limits_entry).
DEFAULT_LIMITS_KEYS = tuple(
    f"/Raster/defaultContrastEnhancementLimits/{kind}" for kind in LIMITS_KINDS
)
LIMITS_ENTRY = "default-contrast-enhancement-limits/%1"


def limits_entry():
    """QGIS >= 4.2 default limits entry, or None on older versions."""
    node = QgsSettingsTree.node("raster")
    if node is None:
        return None
    return next(
        (
            s
            for s in node.childrenSettings()
            if s.definitionKey().endswith(LIMITS_ENTRY)
        ),
        None,
    )


def open_styled_raster(path: str, name: str) -> QgsRasterLayer:
    """Raster layer for a caller that applies its own style.

    QGIS otherwise computes statistics for its default stretch when the layer
    is built, reading the whole raster when it has no overviews.
    """
    options = QgsRasterLayer.LayerOptions()
    options.loadDefaultStyle = False
    store = QgsSettings()
    saved = {
        key: (store.contains(key), store.value(key)) for key in DEFAULT_LIMITS_KEYS
    }
    # Written through the entry: it may read another QgsSettings instance.
    entry = limits_entry()
    saved_entry = {
        kind: (entry.exists(kind), entry.valueAsVariant(kind))
        for kind in (LIMITS_KINDS if entry else ())
    }
    try:
        for key in DEFAULT_LIMITS_KEYS:
            store.setValue(key, "None")
        for kind in saved_entry:
            entry.setVariantValue("None", kind)
        return QgsRasterLayer(path, name, "gdal", options)
    finally:
        for key, (present, saved_value) in saved.items():
            if present:
                store.setValue(key, saved_value)
            else:
                store.remove(key)
        for kind, (present, saved_value) in saved_entry.items():
            if present:
                entry.setVariantValue(saved_value, kind)
            else:
                entry.remove(kind)


# 8-bit visual images too (the INPE Sentinel-2 TCI has no nodata): they
# keep 0 for the fill, so real black is (1, 1, 1) at least.
FILL_TYPES = (
    Qgis.DataType.Byte,
    Qgis.DataType.UInt16,
    Qgis.DataType.Int16,
    Qgis.DataType.UInt32,
    Qgis.DataType.Int32,
)


def hide_black_borders(layer: QgsMapLayer) -> bool:
    """Draws pixels that are 0 in the three shown bands as transparent.

    Scenes served without nodata fill the area outside the image with 0,
    which QGIS draws as opaque black. A single band at 0 is kept (water can
    be 0 in the infrared), and so are rasters with nodata or float bands.
    """
    if layer.type() != Qgis.LayerType.Raster:
        return False
    renderer = layer.renderer()
    provider = layer.dataProvider()
    if renderer is None or renderer.type() != "multibandcolor":
        return False
    for band in range(1, layer.bandCount() + 1):
        if provider.sourceHasNoDataValue(band):
            return False
        if provider.dataType(band) not in FILL_TYPES:
            return False
    black = QgsRasterTransparency.TransparentThreeValuePixel(0, 0, 0, 0.0)
    transparency = renderer.rasterTransparency()
    if transparency is None:
        renderer.setRasterTransparency(QgsRasterTransparency())
        transparency = renderer.rasterTransparency()
    transparency.setTransparentThreeValuePixelList([black])
    return True


SLOW_SIDE = 2048


@dataclass(frozen=True)
class SlowRaster:
    """A remote raster that takes long to draw."""

    width: int
    height: int
    size: int  # bytes, 0 when the server does not say
    jp2: bool = False


def slow_remote_raster(path: str) -> SlowRaster | None:
    """Set for a raster over SLOW_SIDE pixels with no overviews, read at full
    resolution by each view, or in JP2 format. None otherwise.

    GDAL reports the resolution levels of a JP2 as overviews, but they are
    spread over the file: a view of the whole image downloads all of it.
    """
    dataset = gdal.Open(path)
    if dataset is None or dataset.RasterCount == 0:
        return None
    width, height = dataset.RasterXSize, dataset.RasterYSize
    if max(width, height) <= SLOW_SIDE:
        return None
    driver = dataset.GetDriver().ShortName
    jp2 = driver.startswith("JP2") or driver == "JPEG2000"
    if dataset.GetRasterBand(1).GetOverviewCount() and not jp2:
        return None
    stat = gdal.VSIStatL(path)
    return SlowRaster(width, height, stat.size if stat is not None else 0, jp2)


def _without_fill(values: np.ndarray) -> np.ndarray:
    """Drops the 0 that fills scene borders when it would pull the cut down.

    Only for continuous data (over 16 values) where 0 is at least 2 % of the
    sample; a few classes keep 0 as one of them.
    """
    nonzero = values[values != 0]
    if (
        np.unique(values).size > FILL_MIN_UNIQUE
        and nonzero.size >= FILL_MIN_VALUES
        and 1 - nonzero.size / values.size >= FILL_MIN_FRACTION
    ):
        return nonzero
    return values


def rgb_limits(path: str) -> list[tuple[float, float]]:
    """2-98 % cut of the three bands of a composition."""
    limits = band_limits(path)
    return limits if len(limits) == RGB_BANDS else []


def band_limits(path: str) -> list[tuple[float, float]]:
    """2-98 % cumulative cut of the bands QGIS shows, read from an overview.

    Three bands for multiband rasters, one for single bands. Empty when the
    raster is 8-bit (shown without a stretch) or has no valid sample.
    """
    dataset = gdal.Open(path)
    if dataset is None or dataset.RasterCount == 0:
        return []
    if dataset.GetRasterBand(1).DataType == gdal.GDT_Byte:
        return []
    count = RGB_BANDS if dataset.RasterCount >= RGB_BANDS else 1
    side = int(STRETCH_SAMPLE**0.5)
    scale = max(dataset.RasterXSize, dataset.RasterYSize) / side
    width = max(1, round(dataset.RasterXSize / max(scale, 1)))
    height = max(1, round(dataset.RasterYSize / max(scale, 1)))
    limits = []
    for index in range(1, count + 1):
        band = dataset.GetRasterBand(index)
        values = band.ReadAsArray(buf_xsize=width, buf_ysize=height).astype(float)
        nodata = band.GetNoDataValue()
        valid = values[np.isfinite(values)]
        if nodata is not None:
            valid = valid[valid != nodata]
        if valid.size == 0:
            return []
        low, high = np.percentile(_without_fill(valid), CUMULATIVE_CUT)
        limits.append((float(low), float(high)))
    return limits


def stretch_bands(layer: QgsRasterLayer, limits: list[tuple[float, float]]) -> None:
    """Applies band_limits to the gray or RGB renderer QGIS picked."""
    renderer = layer.renderer()
    if len(limits) == RGB_BANDS:
        stretch_rgb(layer, limits)
    elif limits and renderer is not None and renderer.type() == "singlebandgray":
        low, high = limits[0]
        enhancement = QgsContrastEnhancement(layer.dataProvider().dataType(1))
        enhancement.setContrastEnhancementAlgorithm(
            QgsContrastEnhancement.ContrastEnhancementAlgorithm.StretchToMinimumMaximum
        )
        enhancement.setMinimumValue(low)
        enhancement.setMaximumValue(high)
        renderer.setContrastEnhancement(enhancement)


def stretch_rgb(layer: QgsRasterLayer, limits: list[tuple[float, float]]) -> None:
    """Min/max stretch of the first three bands, suited to UInt16 reflectance."""
    if layer.bandCount() < RGB_BANDS or len(limits) < RGB_BANDS:
        return
    renderer = QgsMultiBandColorRenderer(layer.dataProvider(), 1, 2, 3)
    data_type = layer.dataProvider().dataType(1)
    for setter, (low, high) in zip(
        (
            renderer.setRedContrastEnhancement,
            renderer.setGreenContrastEnhancement,
            renderer.setBlueContrastEnhancement,
        ),
        limits,
        strict=False,
    ):
        enhancement = QgsContrastEnhancement(data_type)
        enhancement.setContrastEnhancementAlgorithm(
            QgsContrastEnhancement.ContrastEnhancementAlgorithm.StretchToMinimumMaximum
        )
        enhancement.setMinimumValue(low)
        enhancement.setMaximumValue(high)
        setter(enhancement)
    layer.setRenderer(renderer)


def style_index(
    layer: QgsRasterLayer,
    minimum: float = -1.0,
    maximum: float = 1.0,
    ramp: QgsColorRamp | None = None,
) -> None:
    """Colour ramp over the range of the index (default red-yellow-green)."""
    ramp = ramp or QgsStyle.defaultStyle().colorRamp("RdYlGn")
    function = QgsColorRampShader(minimum, maximum, ramp)
    function.classifyColorRamp()
    shader = QgsRasterShader()
    shader.setRasterShaderFunction(function)
    renderer = QgsSingleBandPseudoColorRenderer(layer.dataProvider(), 1, shader)
    renderer.setClassificationMin(minimum)
    renderer.setClassificationMax(maximum)
    layer.setRenderer(renderer)


def item_geometry(item: Item):
    geometry = geojson_to_geometry(item.geometry)
    bbox = item.bbox or []
    if geometry.isEmpty() and len(bbox) in (BBOX_2D, BBOX_3D):
        # 3D bbox: [w, s, zmin, e, n, zmax]
        flat = bbox if len(bbox) == BBOX_2D else [bbox[0], bbox[1], bbox[3], bbox[4]]
        geometry = bbox_to_geometry(flat)
    return geometry


class FootprintLayer:
    """Single memory layer holding the footprints of the result page."""

    FIELDS = (
        ("id", QMetaType.Type.QString),
        ("collection", QMetaType.Type.QString),
        ("datetime", QMetaType.Type.QString),
        ("cloud_cover", QMetaType.Type.Double),
    )

    def __init__(self, color: QColor) -> None:
        self._layer_id = ""
        self.color = QColor(color)

    def layer(self) -> QgsVectorLayer | None:
        return (
            QgsProject.instance().mapLayer(self._layer_id) if self._layer_id else None
        )

    def _ensure(self) -> QgsVectorLayer:
        layer = self.layer()
        if layer is not None:
            return layer
        layer = QgsVectorLayer(
            "MultiPolygon?crs=EPSG:4326", FOOTPRINT_LAYER_NAME, "memory"
        )
        layer.dataProvider().addAttributes([QgsField(n, t) for n, t in self.FIELDS])
        layer.updateFields()
        self._apply_color(layer)
        QgsProject.instance().addMapLayer(layer)
        self._layer_id = layer.id()
        return layer

    def _apply_color(self, layer: QgsVectorLayer) -> None:
        fill = QColor(self.color)
        fill.setAlpha(40)
        symbol = layer.renderer().symbol()
        symbol.setColor(fill)
        symbol.symbolLayer(0).setStrokeColor(self.color)

    def set_color(self, color: QColor) -> None:
        self.color = QColor(color)
        layer = self.layer()
        if layer is not None:
            self._apply_color(layer)
            layer.triggerRepaint()

    def set_items(self, items: list[Item], *, append: bool = False) -> None:
        layer = self._ensure()
        provider = layer.dataProvider()
        if not append:
            provider.truncate()
        features = []
        for item in items:
            geometry = item_geometry(item)
            if geometry.isEmpty():
                continue
            geometry.convertToMultiType()
            feature = QgsFeature(layer.fields())
            feature.setGeometry(geometry)
            acquired = item.acquired
            feature.setAttributes(
                [
                    item.id,
                    item.collection,
                    acquired.isoformat() if acquired else None,
                    item.cloud_cover,
                ]
            )
            features.append(feature)
        provider.addFeatures(features)
        layer.updateExtents()
        layer.triggerRepaint()

    def clear(self) -> None:
        layer = self.layer()
        if layer is not None:
            layer.dataProvider().truncate()
            layer.triggerRepaint()

    def remove(self) -> None:
        if self.layer() is not None:
            QgsProject.instance().removeMapLayer(self._layer_id)
        self._layer_id = ""


class Highlighter:
    def __init__(self, canvas: QgsMapCanvas, color: QColor) -> None:
        self.canvas = canvas
        self.band = QgsRubberBand(canvas, Qgis.GeometryType.Polygon)
        self.band.setWidth(2)
        self.set_color(color)

    def set_color(self, color: QColor) -> None:
        fill = QColor(color)
        fill.setAlpha(30)
        self.band.setColor(color)
        self.band.setFillColor(fill)

    def show(self, item: Item | None) -> None:
        self.band.reset(Qgis.GeometryType.Polygon)
        if item is None:
            return
        geometry = item_geometry(item)
        if not geometry.isEmpty():
            self.band.setToGeometry(geometry, WGS84)

    def zoom_to(self, item: Item) -> None:
        geometry = item_geometry(item)
        if geometry.isEmpty():
            return
        extent = geometry.boundingBox()
        extent.scale(1.1)
        self.canvas.setReferencedExtent(QgsReferencedRectangle(extent, WGS84))
        self.canvas.refresh()

    def remove(self) -> None:
        self.band.reset(Qgis.GeometryType.Polygon)
        self.canvas.scene().removeItem(self.band)


def local_file_exists(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0
