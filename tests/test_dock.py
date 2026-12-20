# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import time
from types import SimpleNamespace

import numpy as np
import pytest
from osgeo import gdal, osr
from qgis.core import (
    QgsApplication,
    QgsFileUtils,
    QgsProject,
    QgsSingleBandPseudoColorRenderer,
)
from qgis.testing.mocked import get_iface

from emi_stac.core import recipes
from emi_stac.core.composites import available_products
from emi_stac.core.download_service import DownloadResult, DownloadStatus
from emi_stac.models.item import Item
from emi_stac.ui.dock_widget import EmiStacDock


@pytest.fixture
def dock():
    widget = EmiStacDock(get_iface())
    yield widget
    widget.shutdown()
    widget.deleteLater()


def test_dock_builds(dock):
    assert dock.windowTitle() == "EmiSTAC"
    assert dock.stack.count() == 2


def test_details_page(dock, load_fixture):
    item = Item.from_dict(load_fixture("item_earth_search_s2.json"))
    dock.show_details(item)
    details = dock.details
    assert dock.stack.currentIndex() == 1
    assert details.images_group.title().startswith("Images (")
    assert (
        details.compositions_group.isVisibleTo(dock)
        or not details.compositions_group.boxes
    )
    box, asset = details.images_group.boxes[0]
    box.setChecked(True)
    assert details.selected_assets() == [asset]
    assert "1" in details.selected_label.text()
    dock.show_results()
    assert dock.stack.currentIndex() == 0


def test_collapsed_groups_hide_new_entries(dock, load_fixture):

    # Qt shows new children of a visible widget on the next event loop pass.
    item = Item.from_dict(load_fixture("item_bdc_cbers.json"))
    dock.show_details(item)
    dock.show()
    group = dock.details.resources_group
    group.setCollapsed(True)
    dock.show_details(item)
    for _ in range(5):
        QgsApplication.processEvents()
    assert group.isCollapsed()
    box = group.boxes[0][0]
    assert not box.isVisibleTo(group)
    group.setCollapsed(False)
    assert box.isVisibleTo(group)


def test_results_cards(dock, load_fixture):
    items = [
        Item.from_dict(load_fixture(name))
        for name in ("item_earth_search_s2.json", "item_bdc_cbers.json")
    ]
    dock.model.set_items(items)
    assert dock.model.rowCount() == 2
    dock.view.resize(400, 600)
    dock.view.grab()


def _write_band(path, value):

    ds = gdal.GetDriverByName("GTiff").Create(str(path), 10, 10, 1, gdal.GDT_UInt16)
    ds.SetGeoTransform([500000, 10, 0, 7400000, 0, -10])
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(32723)
    ds.SetProjection(srs.ExportToWkt())
    ds.GetRasterBand(1).WriteArray(np.full((10, 10), value, dtype=np.uint16))
    ds = None
    return str(path)


def _wait_for_layers(count, timeout_s=20):

    deadline = time.time() + timeout_s
    while len(QgsProject.instance().mapLayers()) < count and time.time() < deadline:
        QgsApplication.processEvents()
        time.sleep(0.05)
    return QgsProject.instance().mapLayers()


def test_products_are_added_to_map(dock, tmp_path):

    QgsProject.instance().clear()
    bands = {"blue": 100, "green": 200, "red": 300, "nir": 900}
    assets = {
        name: {
            "href": _write_band(tmp_path / f"{name}.tif", value),
            "type": "image/tiff; application=geotiff; profile=cloud-optimized",
            "eo:bands": [{"common_name": name}],
        }
        for name, value in bands.items()
    }
    item = Item.from_dict({"id": "local", "collection": "c", "assets": assets})
    dock.vrt_dir = tmp_path / "vrt"
    compositions, indices = available_products(item)
    ndvi = next(p for p in indices if p.key == "ndvi")
    dock.add_product(item, compositions[0])
    dock.add_product(item, ndvi)
    layers = list(_wait_for_layers(2).values())
    assert len(layers) == 2
    index_layer = next(lyr for lyr in layers if "NDVI" in lyr.name())
    assert isinstance(index_layer.renderer(), QgsSingleBandPseudoColorRenderer)
    value, ok = index_layer.dataProvider().sample(index_layer.extent().center(), 1)
    assert ok
    assert abs(value - 0.5) < 1e-6
    rgb = next(lyr for lyr in layers if lyr is not index_layer)
    assert rgb.bandCount() == 3
    QgsProject.instance().clear()


def test_single_asset_opens_in_background(dock, tmp_path):

    QgsProject.instance().clear()
    item = Item.from_dict(
        {
            "id": "single",
            "collection": "c",
            "assets": {
                "nir": {
                    "href": _write_band(tmp_path / "nir.tif", 900),
                    "type": "image/tiff; application=geotiff; profile=cloud-optimized",
                    "eo:bands": [{"common_name": "nir"}],
                }
            },
        }
    )
    dock.load_asset(item, item.assets["nir"])
    layers = list(_wait_for_layers(1).values())
    assert [layer.name() for layer in layers] == ["single nir"]
    assert layers[0].thread() == QgsApplication.instance().thread()
    QgsProject.instance().clear()


def test_natural_color_matches_band_keys(dock, tmp_path):

    # No visual asset, no common names and no collection rule: the asset keys.
    QgsProject.instance().clear()
    assets = {
        key: {
            "href": _write_band(tmp_path / f"{key}.tif", value),
            "type": "image/tiff; application=geotiff; profile=cloud-optimized",
        }
        for key, value in {"Red": 300, "Green": 200, "Blue": 100}.items()
    }
    item = Item.from_dict({"id": "keys", "collection": "other", "assets": assets})
    dock.vrt_dir = tmp_path / "vrt"
    dock.add_product(item, recipes.builtin(recipes.RGB, "natural_color"))
    layers = list(_wait_for_layers(1).values())
    assert len(layers) == 1
    assert layers[0].bandCount() == 3
    QgsProject.instance().clear()


def test_eye_opens_a_single_band_image(dock, tmp_path):

    # Panchromatic bands and mosaics have one raster and no RGB bands.
    QgsProject.instance().clear()
    assets = {
        "thumbnail": {
            "href": str(tmp_path / "t.png"),
            "type": "image/png",
            "roles": ["thumbnail"],
        },
        "BAND1": {
            "href": _write_band(tmp_path / "pan.tif", 500),
            "type": "image/tiff; application=geotiff; profile=cloud-optimized",
            "roles": ["data"],
        },
    }
    item = Item.from_dict({"id": "pan", "collection": "CBERS4-PAN5M", "assets": assets})
    dock.add_product(item, recipes.builtin(recipes.RGB, "natural_color"))
    layers = list(_wait_for_layers(1).values())
    assert [layer.name() for layer in layers] == ["pan BAND1"]
    QgsProject.instance().clear()


def test_eye_is_grey_without_image_or_rgb_bands():

    from emi_stac.ui.result_delegate import ACTION_DOWNLOAD, ACTION_VIEW, ResultDelegate

    cog = "image/tiff; application=geotiff; profile=cloud-optimized"
    radar = Item.from_dict(
        {
            "id": "s1",
            "collection": "sentinel-1-rtc",
            "assets": {k: {"href": f"/x/{k}.tif", "type": cog} for k in ("vv", "vh")},
        }
    )
    pan = Item.from_dict(
        {
            "id": "pan",
            "collection": "c",
            "assets": {"b1": {"href": "/x/b.tif", "type": cog}},
        }
    )
    delegate = ResultDelegate()
    assert not delegate.enabled(radar, ACTION_VIEW)
    assert delegate.enabled(radar, ACTION_DOWNLOAD)
    assert delegate.enabled(pan, ACTION_VIEW)


def test_slow_remote_raster(tmp_path):

    from emi_stac.core.layers import slow_remote_raster

    def raster(name, width, *, overviews=False, tiled=False):
        path = str(tmp_path / name)
        options = ["TILED=YES"] if tiled else ["BLOCKYSIZE=1"]
        ds = gdal.GetDriverByName("GTiff").Create(
            path, width, 100, 3, gdal.GDT_Byte, options
        )
        if overviews:
            ds.BuildOverviews("NEAREST", [2])
        ds = None
        return path

    # Strips of one row and no overviews, like the Amazonia-1 WFI bands.
    big = slow_remote_raster(raster("big.tif", 3000))
    assert (big.width, big.height) == (3000, 100)
    assert big.size > 0
    assert slow_remote_raster(raster("tiled.tif", 3000, tiled=True)) is not None
    # Only the missing overviews start the notice.
    assert slow_remote_raster(raster("ovr.tif", 3000, overviews=True)) is None
    assert slow_remote_raster(raster("small.tif", 2048)) is None


def _choose(dock, choice, text):

    from qgis.PyQt.QtWidgets import QPushButton

    card = dock.notice.cards[-1]
    assert not dock.notice.isHidden()
    assert text in card.text.text(), card.text.text()
    if choice == "Cancel":
        card.close_button.click()
    else:
        next(b for b in card.findChildren(QPushButton) if b.text() == choice).click()
    assert card not in dock.notice.cards
    return card


@pytest.mark.parametrize("choice", ["Open remotely", "Download", "Cancel"])
def test_slow_raster_asks_before_opening(dock, monkeypatch, choice):

    from emi_stac.core.layers import SlowRaster
    from emi_stac.models.asset import Asset
    from emi_stac.tasks import layer_task
    from emi_stac.tasks.layer_task import LayerTask
    from emi_stac.utils.authentication import ConnectionAuth

    slow = SlowRaster(43192, 25595, 16_250_955)
    monkeypatch.setattr(layer_task, "slow_remote_raster", lambda _path: slow)
    asset = Asset(
        key="visual",
        href="https://data.example.org/mosaic.tif",
        media_type="image/tiff; application=geotiff",
    )
    item = Item.from_dict({"id": "mosaic", "collection": "c", "assets": {}})
    task = LayerTask("mosaic visual", asset, ConnectionAuth(), check_overviews=True)
    task.finished(task.run())
    assert task.slow == slow
    assert task.layer is None

    opened, downloads = [], []
    monkeypatch.setattr(dock, "_add_asset", lambda *_a, **k: opened.append(k))
    monkeypatch.setattr(
        dock, "download_selection", lambda *_a, **k: downloads.append(k) or []
    )
    dock._on_layer_done(task, item)  # noqa: SLF001
    card = dock.notice.cards[-1]
    assert card.title.text() == "Image not optimized for remote access"
    size = QgsFileUtils.representFileSize(16_250_955)
    assert f"<b>Download the file ({size})</b>" in card.text.text()
    _choose(dock, choice, "The image visual is not optimized for remote access.")
    expected = [{"check_overviews": False}] if choice == "Open remotely" else []
    assert opened == expected
    assert downloads == ([{"to_cache": True}] if choice == "Download" else [])


def test_remote_raster_is_checked_not_its_media_type(dock, monkeypatch):

    # A GeoTIFF without the COG profile opens without asking first: the file
    # itself is checked by LayerTask.
    from emi_stac.models.asset import Asset

    added = []
    monkeypatch.setattr(dock, "_add_asset", lambda *a, **_k: added.append(a[1].key))
    asset = Asset(
        key="BAND3", href="https://data.example.org/b3.tif", media_type="image/tiff"
    )
    item = Item.from_dict({"id": "wfi", "collection": "c", "assets": {}})
    cards = len(dock.notice.cards)
    dock.load_asset(item, asset)
    assert added == ["BAND3"]
    assert len(dock.notice.cards) == cards


def test_slow_vector_uses_the_same_notice(dock, monkeypatch):

    from emi_stac.models.asset import Asset

    added = []
    monkeypatch.setattr(dock, "_add_asset", lambda *a, **_k: added.append(a[1].key))
    asset = Asset(
        key="roads",
        href="https://data.example.org/roads.geojson",
        media_type="application/geo+json",
    )
    item = Item.from_dict({"id": "v", "collection": "c", "assets": {}})
    dock.load_asset(item, asset)
    assert added == []
    card = _choose(dock, "Open remotely", "The file roads is not optimized")
    assert "<b>Download the file</b>" in card.text.text()
    assert added == ["roads"]


def _wfi_item():
    assets = {
        key: {
            "href": f"https://data.example.org/{key.lower()}.tif",
            "type": "image/tiff",
            "roles": ["data"],
            "eo:bands": [{"name": key, "common_name": name}],
        }
        for key, name in {"B3": "red", "B2": "green", "B1": "blue"}.items()
    }
    return Item.from_dict({"id": "wfi", "collection": "c", "assets": assets})


def _wait_for_card(dock, text, timeout_s=20):
    deadline = time.time() + timeout_s
    while (
        not any(text in c.text.text() for c in dock.notice.cards)
        and time.time() < deadline
    ):
        QgsApplication.processEvents()
        time.sleep(0.05)


@pytest.mark.parametrize("choice", ["Open remotely", "Download", "Cancel"])
def test_slow_composition_asks_before_building(dock, monkeypatch, tmp_path, choice):

    from emi_stac.core.layers import SlowRaster
    from emi_stac.tasks import vrt_task

    slow = SlowRaster(17127, 14810, 16_000_000)
    checked = []

    def check(path):
        checked.append(path)
        return slow if path.endswith(("b3.tif", "b2.tif")) else None

    monkeypatch.setattr(vrt_task, "slow_remote_raster", check)
    monkeypatch.setattr(
        "emi_stac.ui.dock_widget.settings.cache_dir", lambda: str(tmp_path)
    )
    item = _wfi_item()
    dock.vrt_dir = tmp_path / "vrt"
    dock.view_item(item)
    assert any("Preparing Natural color" in c.text.text() for c in dock.notice.cards)
    _wait_for_card(dock, "not optimized")
    assert len(checked) == 3
    # The preparing card gives way to the notice.
    assert not any("Preparing" in c.text.text() for c in dock.notice.cards)
    built, downloads = [], []
    monkeypatch.setattr(dock, "_add_bands", lambda *_a, **k: built.append(k))
    monkeypatch.setattr(
        dock,
        "download_selection",
        lambda _item, entries, **_k: (
            downloads.append([a.key for a in entries])
            or [f"key-{a.key}" for a in entries]
        ),
    )
    card = _choose(dock, choice, "The bands B3 and B2 of the composition Natural color")
    size = QgsFileUtils.representFileSize(32_000_000)
    assert f"<b>Download the files ({size})</b>" in card.text.text()
    expected = [{"check_overviews": False}] if choice == "Open remotely" else []
    assert built == expected
    assert downloads == ([["B3", "B2"]] if choice == "Download" else [])
    if choice == "Download":
        # The bands are not added alone; the composition waits for both.
        assert "key-B3" not in dock._pending_load  # noqa: SLF001
        request = SimpleNamespace(key="key-B3", destination=tmp_path / "b3.tif")
        result = SimpleNamespace(request=request, ok=True, denied="", error="")
        dock._on_download_finished(result)  # noqa: SLF001
        assert built == []
        request.key = "key-B2"
        dock._on_download_finished(result)  # noqa: SLF001
        assert built == [{}]


def test_preparing_card_offers_cancel(dock, monkeypatch, tmp_path):

    from qgis.PyQt.QtWidgets import QPushButton

    from emi_stac.tasks import vrt_task
    from emi_stac.ui import dock_widget

    monkeypatch.setattr(dock_widget, "CANCEL_AFTER_MS", 0)
    started = []
    monkeypatch.setattr(dock.registry, "start", lambda task: started.append(task))
    monkeypatch.setattr(vrt_task, "slow_remote_raster", lambda _path: None)
    dock.vrt_dir = tmp_path / "vrt"
    dock.view_item(_wfi_item())
    card = dock.notice.cards[-1]
    assert "Preparing Natural color" in card.text.text()
    deadline = time.time() + 5
    while not card.findChildren(QPushButton) and time.time() < deadline:
        QgsApplication.processEvents()
        time.sleep(0.02)
    next(b for b in card.findChildren(QPushButton) if b.text() == "Cancel").click()
    assert started[0].isCanceled()
    assert card not in dock.notice.cards


def test_messages_stack_at_the_bottom(dock):

    from qgis.core import Qgis

    from emi_stac.ui.widgets.notice_panel import MAX_CARDS

    notice = dock.notice
    for card in list(notice.cards):
        card.dismiss()
    asked = notice.show_notice("Choose", choices=[("OK", lambda: None)])
    for i in range(MAX_CARDS + 2):
        dock.message(f"message {i}", Qgis.MessageLevel.Info)
    assert len(notice.cards) == MAX_CARDS
    assert asked in notice.cards  # a pending choice is kept
    assert notice.cards[-1].text.text() == f"message {MAX_CARDS + 1}"
    for card in list(notice.cards):
        card.dismiss()
    assert notice.isHidden()


def test_task_layers_are_created_in_main_thread(dock, tmp_path, monkeypatch):

    # A QGIS layer or CRS built in a worker thread breaks the transforms.
    from qgis.core import QgsRasterLayer
    from qgis.PyQt.QtCore import QThread

    from emi_stac.core import layers as layers_module
    from emi_stac.tasks import layer_task, vrt_task

    threads = []

    class Spy(QgsRasterLayer):
        def __init__(self, *args):
            threads.append(QThread.currentThread())
            super().__init__(*args)

    monkeypatch.setattr(layers_module, "QgsRasterLayer", Spy)
    assert layer_task.create_layer is layers_module.create_layer
    assert vrt_task.open_styled_raster is layers_module.open_styled_raster
    QgsProject.instance().clear()
    bands = {"red": 300, "green": 200, "blue": 100, "nir": 900}
    assets = {
        name: {
            "href": _write_band(tmp_path / f"{name}.tif", value),
            "type": "image/tiff; application=geotiff; profile=cloud-optimized",
            "eo:bands": [{"common_name": name}],
        }
        for name, value in bands.items()
    }
    item = Item.from_dict({"id": "main", "collection": "c", "assets": assets})
    dock.vrt_dir = tmp_path / "vrt"
    compositions, indices = available_products(item)
    dock.add_product(item, next(p for p in indices if p.key == "ndvi"))
    dock.add_product(item, next(p for p in compositions if p.key == "false_color"))
    dock.load_asset(item, item.assets["nir"])
    layers = list(_wait_for_layers(3).values())
    assert len(layers) == 3
    assert threads == [QgsApplication.instance().thread()] * 3
    index_layer = next(lyr for lyr in layers if "NDVI" in lyr.name())
    assert isinstance(index_layer.renderer(), QgsSingleBandPseudoColorRenderer)
    QgsProject.instance().clear()


def test_styled_raster_keeps_user_limits(tmp_path):

    from qgis.core import QgsSettings

    from emi_stac.core.layers import DEFAULT_LIMITS_KEYS, open_styled_raster

    store = QgsSettings()
    key = DEFAULT_LIMITS_KEYS[0]
    store.setValue(key, "MinMax")
    try:
        layer = open_styled_raster(_write_band(tmp_path / "b.tif", 5), "b")
        assert layer.isValid()
        assert store.value(key) == "MinMax"
    finally:
        store.remove(key)
    assert not store.contains(key)


@pytest.mark.parametrize("enabled", [True, False])
def test_black_borders_option(dock, tmp_path, enabled):

    from emi_stac.utils import settings

    settings.set_transparent_borders(enabled)
    try:
        QgsProject.instance().clear()
        assets = {
            name: {
                "href": _write_band(tmp_path / f"{name}.tif", value),
                "type": "image/tiff; application=geotiff; profile=cloud-optimized",
                "eo:bands": [{"common_name": name}],
            }
            for name, value in {"red": 3, "green": 2, "blue": 1}.items()
        }
        item = Item.from_dict({"id": "fill", "collection": "c", "assets": assets})
        dock.vrt_dir = tmp_path / "vrt"
        dock.add_product(item, recipes.builtin(recipes.RGB, "natural_color"))
        (layer,) = _wait_for_layers(1).values()
        transparency = layer.renderer().rasterTransparency()
        pixels = transparency.transparentThreeValuePixelList() if transparency else []
        assert len(pixels) == (1 if enabled else 0)
    finally:
        settings.set_transparent_borders(settings.DEFAULT_TRANSPARENT_BORDERS)
        QgsProject.instance().clear()


def test_black_borders_of_8_bit_visual_image(dock, tmp_path):

    # INPE Sentinel-2 TCI: three 8-bit bands, no nodata, 0 around the scene.
    QgsProject.instance().clear()
    path = tmp_path / "tci.tif"
    ds = gdal.GetDriverByName("GTiff").Create(str(path), 20, 20, 3, gdal.GDT_Byte)
    ds.SetGeoTransform([500000, 10, 0, 9000000, 0, -10])
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(32724)
    ds.SetProjection(srs.ExportToWkt())
    for band in range(1, 4):
        ds.GetRasterBand(band).WriteArray(np.full((20, 20), 80, dtype=np.uint8))
    ds = None
    assets = {
        "TCI": {
            "href": str(path),
            "type": "image/tiff; application=geotiff; profile=cloud-optimized",
            "roles": ["visual"],
        }
    }
    item = Item.from_dict({"id": "tci", "collection": "S2_L2A-1", "assets": assets})
    dock.add_product(item, recipes.builtin(recipes.RGB, "natural_color"))
    (layer,) = _wait_for_layers(1).values()
    pixels = layer.renderer().rasterTransparency().transparentThreeValuePixelList()
    assert len(pixels) == 1
    QgsProject.instance().clear()


def test_rgb_limits_cut_two_percent(tmp_path):

    from emi_stac.core.layers import rgb_limits

    path = str(tmp_path / "rgb.tif")
    ds = gdal.GetDriverByName("GTiff").Create(path, 100, 100, 3, gdal.GDT_UInt16)
    values = np.arange(10000, dtype=np.uint16).reshape(100, 100)
    for band in range(1, 4):
        ds.GetRasterBand(band).WriteArray(values)
    ds = None
    (low, high), *_ = rgb_limits(path)
    assert 150 < low < 250
    assert 9750 < high < 9850


def test_rgb_limits_ignore_zero_borders(tmp_path):

    from emi_stac.core.layers import rgb_limits

    path = str(tmp_path / "border.tif")
    ds = gdal.GetDriverByName("GTiff").Create(path, 100, 100, 3, gdal.GDT_UInt16)
    values = np.arange(1000, 11000, dtype=np.uint16).reshape(100, 100)
    values[:, :30] = 0  # 30 % of black border, no nodata
    for band in range(1, 4):
        ds.GetRasterBand(band).WriteArray(values)
    ds = None
    (low, _high), *_ = rgb_limits(path)
    assert low > 1000


def test_single_asset_gets_gdal_stretch(tmp_path):

    from emi_stac.core.layers import band_limits, create_layer
    from emi_stac.models.asset import Asset
    from emi_stac.utils.authentication import ConnectionAuth

    path = str(tmp_path / "pan.tif")
    ds = gdal.GetDriverByName("GTiff").Create(path, 100, 100, 1, gdal.GDT_UInt16)
    ds.GetRasterBand(1).WriteArray(np.arange(10000, dtype=np.uint16).reshape(100, 100))
    ds = None
    asset = Asset(key="band1", href=path, media_type="image/tiff")
    limits = band_limits(path)
    layer = create_layer(asset, "pan", ConnectionAuth(), path, limits)
    enhancement = layer.renderer().contrastEnhancement()
    assert enhancement.minimumValue() == pytest.approx(limits[0][0])
    assert enhancement.maximumValue() == pytest.approx(limits[0][1])
    assert 150 < enhancement.minimumValue() < 250


def test_byte_asset_skips_qgis_statistics(tmp_path):

    from emi_stac.core.layers import band_limits, create_layer
    from emi_stac.models.asset import Asset
    from emi_stac.utils.authentication import ConnectionAuth

    path = str(tmp_path / "visual.tif")
    ds = gdal.GetDriverByName("GTiff").Create(path, 100, 100, 3, gdal.GDT_Byte)
    for band in range(1, 4):
        ds.GetRasterBand(band).Fill(band * 50)
    ds = None
    asset = Asset(key="visual", href=path, media_type="image/tiff")
    limits = band_limits(path)
    assert limits == []
    layer = create_layer(asset, "visual", ConnectionAuth(), path, limits)
    assert layer.isValid()
    del layer
    # QGIS saves the statistics it computed, reading the whole raster:
    # slow on remote files without overviews.
    assert not (tmp_path / "visual.tif.aux.xml").exists()


def test_downloaded_asset_is_added_to_map(dock, tmp_path, monkeypatch):

    QgsProject.instance().clear()
    monkeypatch.setattr(
        "emi_stac.ui.dock_widget.settings.download_dir", lambda: str(tmp_path)
    )
    requests = []
    monkeypatch.setattr(dock.downloads, "enqueue", lambda r: requests.append(r) or True)
    item = Item.from_dict(
        {
            "id": "remote",
            "collection": "c",
            "assets": {
                "nir": {
                    "href": "https://example.com/nir.tif",
                    "type": "image/tiff; application=geotiff; profile=cloud-optimized",
                }
            },
        }
    )
    dock.download_selection(item, [item.assets["nir"]])
    assert len(requests) == 1
    destination = requests[0].destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    _write_band(destination, 900)
    dock.downloads.finished.emit(DownloadResult(requests[0], DownloadStatus.DONE))
    layers = list(_wait_for_layers(1).values())
    assert [layer.name() for layer in layers] == ["remote nir"]
    assert layers[0].source() == str(destination)
    QgsProject.instance().clear()


def test_sort_menu_in_toolbar(dock, monkeypatch):
    from emi_stac.models.catalog import ItemPage
    from emi_stac.models.search_params import SortOrder
    from emi_stac.utils import settings

    settings.set_sort_order(SortOrder.NEWEST)
    labels = [a.text() for a in dock.sort_button.menu().actions()]
    assert labels == ["Newest first", "Oldest first", "Least cloudy first"]
    assert dock.sort_actions[SortOrder.NEWEST].isChecked()
    assert "Newest first" in dock.sort_button.toolTip()

    searches = []
    monkeypatch.setattr(dock, "search", lambda: searches.append(1))
    dock.sort_actions[SortOrder.OLDEST].trigger()
    assert settings.sort_order() == SortOrder.OLDEST
    assert searches == []  # nothing to search again yet

    items = [
        Item.from_dict(
            {
                "id": f"s{day}",
                "collection": "c",
                "properties": {"datetime": f"2026-01-0{day}T10:00:00Z"},
            }
        )
        for day in (5, 2, 8)
    ]
    # A catalog without the sort extension: the loaded images are sorted here.
    dock._local_sort = SortOrder.OLDEST  # noqa: SLF001
    dock._on_page_loaded(ItemPage(items[:2]), False)  # noqa: SLF001
    dock._on_page_loaded(ItemPage(items[2:]), True)  # noqa: SLF001
    assert [it.id for it in dock.model.items] == ["s2", "s5", "s8"]

    dock.sort_actions[SortOrder.LEAST_CLOUDY].trigger()
    assert searches == [1]
    dock.sort_actions[SortOrder.LEAST_CLOUDY].setEnabled(False)  # no eo:cloud_cover
    assert dock.sort_order() == SortOrder.NEWEST
    settings.set_sort_order(SortOrder.NEWEST)


def test_filter_button_and_dialog(dock, monkeypatch):
    from qgis.PyQt.QtWidgets import QComboBox, QSpinBox

    from emi_stac.core.connections import ConnectionInfo
    from emi_stac.core.queryables import parse_queryables
    from emi_stac.models.search_params import Condition, SearchParams
    from emi_stac.ui.filter_dialog import FilterDialog
    from emi_stac.utils import settings

    url = "https://filters.example.org/v1"
    monkeypatch.setattr(dock.session, "connection", ConnectionInfo("f", url))
    monkeypatch.setattr(dock.search_panel, "current_collection", lambda: "s2")
    settings.set_filters(f"{url}|s2", [])
    monkeypatch.setattr(dock.session, "load_queryables", lambda _cid: None)
    dock._on_collection_changed("s2")  # noqa: SLF001
    assert not dock.filter_button.isEnabled()
    assert "Reading" in dock.filter_button.toolTip()

    dock.session.queryables_loaded.emit("s2", [])
    assert not dock.filter_button.isEnabled()
    assert "no filters" in dock.filter_button.toolTip()

    queryables = parse_queryables(
        {
            "properties": {
                "sat:orbit_state": {
                    "enum": ["ascending", "descending"],
                    "type": "string",
                    "title": "Orbit State",
                },
                "sat:relative_orbit": {
                    "type": "integer",
                    "minimum": 1,
                    "title": "Relative Orbit",
                },
            }
        }
    )
    dock.session.queryables_loaded.emit("s2", queryables)
    assert dock.filter_button.isEnabled()
    assert not dock.filter_button.isChecked()

    dock._show_filters()  # noqa: SLF001
    dialog = dock._filter_dialog  # noqa: SLF001
    assert isinstance(dialog, FilterDialog)
    assert dialog.isModal()
    assert dialog.list.count() == 0
    # Four rows in view, the rest scrolls.
    assert dialog.list.height() < 5 * 34
    form = dialog.form
    form.field_combo.setCurrentIndex(form.field_combo.findData("sat:relative_orbit"))
    assert isinstance(form.value_widget, QSpinBox)
    assert form.value_widget.minimum() == 1
    form.op_combo.setCurrentIndex(form.op_combo.findData(">="))
    form.value_widget.setValue(50)
    dialog.submit_button.click()
    form.field_combo.setCurrentIndex(form.field_combo.findData("sat:orbit_state"))
    assert isinstance(form.value_widget, QComboBox)  # orbit state choices
    form.value_widget.setCurrentIndex(form.value_widget.findData("ascending"))
    dialog.submit_button.click()
    assert dialog.list.count() == 2
    assert "Filters (2)" in dialog.header.text()

    # Edit the second filter from its row icon.
    dialog.trigger(1, "edit")
    assert dialog.submit_button.text() == "Update"
    assert dialog.cancel_button.isVisible() or not dialog.isVisible()
    form.value_widget.setCurrentIndex(form.value_widget.findData("descending"))
    dialog.submit_button.click()
    assert dialog.list.count() == 2

    searches = []
    monkeypatch.setattr(dock, "search", lambda: searches.append(1))
    dialog.ok_button.click()
    expected = [
        Condition("sat:relative_orbit", ">=", 50),
        Condition("sat:orbit_state", "=", "descending"),
    ]
    assert dock.active_filters() == expected
    assert dock.filter_button.isChecked()
    assert "Relative Orbit ≥ 50" in dock.filter_button.toolTip()
    assert "Orbit State = descending" in dock.filter_button.toolTip()
    assert searches == []  # no results yet

    # The dialog opens with the saved filters; a removed row is dropped.
    dock._show_filters()  # noqa: SLF001
    dialog = dock._filter_dialog  # noqa: SLF001
    assert dialog.conditions() == expected
    dialog.trigger(0, "remove")
    assert dialog.conditions() == expected[1:]
    dialog.reject()
    assert dock.active_filters() == expected  # Cancel keeps them
    dock._show_filters()  # noqa: SLF001
    dialog = dock._filter_dialog  # noqa: SLF001
    dialog.reset_button.click()
    assert dialog.conditions() == []
    dialog.ok_button.click()
    assert dock.active_filters() == []
    assert not dock.filter_button.isChecked()

    settings.set_filters(f"{url}|s2", [{"name": "gone", "op": "=", "value": 1}])
    assert dock.active_filters() == []  # not offered by the collection

    captured = []
    settings.set_filters(
        f"{url}|s2", [{"name": "sat:orbit_state", "op": "=", "value": "ascending"}]
    )
    monkeypatch.setattr(
        dock.search_panel,
        "params",
        lambda: (SearchParams(collections=["s2"]), ""),
    )
    monkeypatch.setattr(dock.session, "search", lambda params: captured.append(params))
    EmiStacDock.search(dock)
    assert captured[0].filters == [Condition("sat:orbit_state", "=", "ascending")]
    settings.set_filters(f"{url}|s2", [])


def test_search_by_id_mode(dock, monkeypatch):
    from emi_stac.ui.search_panel import SEARCH_ID, SEARCH_LOCATION, parse_ids

    panel = dock.search_panel
    assert dock.search_mode() == SEARCH_LOCATION
    labels = [a.text() for a in dock.mode_button.menu().actions()]
    assert labels == [
        "Search by location",
        "Search by exact id",
        "Search by part of the id",
    ]
    location_icon = dock.mode_button.icon().cacheKey()

    dock.mode_actions[SEARCH_ID].trigger()
    assert dock.search_mode() == SEARCH_ID
    assert dock.mode_button.icon().cacheKey() != location_icon
    assert dock.mode_button.toolTip() == "Search by exact id"
    assert panel.aoi_combo.isHidden()
    assert not panel.id_edit.isHidden()
    assert panel.layer_combo.isHidden()
    assert not panel.start_edit.isEnabled()
    assert not panel.cloud_slider.isEnabled()
    assert not dock.filter_button.isEnabled()

    monkeypatch.setattr(panel, "current_collection", lambda: "s2")
    params, error = panel.params()
    assert params is None
    assert error == "Type the id of an image."
    panel.id_edit.setText(" S2A_1, S2B_2;S2A_1 ")
    params, _error = panel.params()
    assert params.ids == ["S2A_1", "S2B_2"]
    assert params.bbox is None
    assert params.max_cloud is None
    assert parse_ids("a b,c") == ["a", "b", "c"]

    searches = []
    panel.searchRequested.connect(lambda: searches.append(1))
    panel.id_edit.returnPressed.emit()
    assert searches == [1]

    dock.mode_actions[SEARCH_LOCATION].trigger()
    assert panel.id_edit.isHidden()
    assert not panel.aoi_combo.isHidden()
    assert panel.start_edit.isEnabled()


def test_search_by_part_of_the_id(dock, monkeypatch):
    from emi_stac.models.catalog import ItemPage
    from emi_stac.ui.search_panel import SEARCH_LOCATION, SEARCH_TEXT

    panel = dock.search_panel
    dock.mode_actions[SEARCH_TEXT].trigger()
    assert dock.mode_button.toolTip() == "Search by part of the id"
    assert panel.id_edit.placeholderText() == "Part of the image id"
    monkeypatch.setattr(panel, "current_collection", lambda: "s2")
    assert panel.params()[1] == "Type part of the image id."
    panel.id_edit.setText(" T23KLP ")
    params, _error = panel.params()
    assert params.id_text == "T23KLP"
    assert params.ids == []

    messages = []
    monkeypatch.setattr(dock, "message", lambda text, _level: messages.append(text))
    searches = []
    monkeypatch.setattr(dock.session, "search", lambda p: searches.append(p))
    dock._id_like = False  # noqa: SLF001
    dock.search()
    assert searches == []
    assert "does not search by part of the id" in messages[-1]

    # The catalog ignored the like filter: the results are dropped.
    dock._id_like = True  # noqa: SLF001
    dock._check_id_like = True  # noqa: SLF001
    page = ItemPage([Item.from_dict({"id": "x", "properties": {}})])
    page.client_filtered = 3
    dock._on_page_loaded(page, False)  # noqa: SLF001
    assert dock.model.rowCount() == 0
    assert not dock._id_like  # noqa: SLF001
    assert len(messages) == 2
    dock.mode_actions[SEARCH_LOCATION].trigger()
