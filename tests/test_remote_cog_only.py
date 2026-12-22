# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Images not declared as COG are added to the map only from disk."""

from types import SimpleNamespace

import pytest
from qgis.PyQt.QtWidgets import QPushButton
from qgis.testing.mocked import get_iface

from emi_stac.core import recipes
from emi_stac.core.asset_service import destination_path
from emi_stac.core.layers import SlowRaster
from emi_stac.models.item import Item
from emi_stac.ui.dock_widget import EmiStacDock
from emi_stac.ui.result_delegate import (
    VIEW_DOWNLOAD_FIRST,
    VIEW_NOTHING,
    VIEW_READY,
    ResultDelegate,
)
from emi_stac.ui.settings_dialog import SettingsDialog
from emi_stac.utils import settings

TIFF = "image/tiff; application=geotiff"
COG = TIFF + "; profile=cloud-optimized"
JP2 = "image/jp2"
COLORS = {"B4": "red", "B3": "green", "B2": "blue"}


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "cache_dir", lambda: str(tmp_path / "cache"))
    monkeypatch.setattr(settings, "download_dir", lambda: str(tmp_path / "files"))
    (tmp_path / "files").mkdir()


@pytest.fixture
def dock():
    widget = EmiStacDock(get_iface())
    yield widget
    widget.shutdown()
    widget.deleteLater()


def _asset(key, media_type, **extra):
    return {"href": f"https://example.org/{key}", "type": media_type, **extra}


def _item(uid, **types):
    """Bands B4, B3, B2 and B8 by media type, and the other keys as given."""
    names = {**COLORS, "B8": "nir"}
    assets = {
        key: _asset(
            key,
            media_type,
            **({"eo:bands": [{"common_name": names[key]}]} if key in names else {}),
        )
        for key, media_type in types.items()
    }
    return Item.from_dict({"id": uid, "collection": "c", "assets": assets})


def _save(item, *keys):
    for key in keys:
        path = destination_path(settings.cache_dir(), item, item.assets[key])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")


@pytest.mark.parametrize(
    ("types", "state"),
    [
        ({"visual": COG, "B4": JP2, "B3": JP2, "B2": JP2}, VIEW_READY),
        ({"visual": JP2, "B4": COG, "B3": COG, "B2": COG}, VIEW_DOWNLOAD_FIRST),
        ({"B4": COG, "B3": COG, "B2": COG}, VIEW_READY),
        ({"B4": COG, "B3": TIFF, "B2": COG}, VIEW_DOWNLOAD_FIRST),
        ({"pan": TIFF}, VIEW_DOWNLOAD_FIRST),
        ({"pan": COG}, VIEW_READY),
        ({"notes": "text/plain"}, VIEW_NOTHING),
    ],
)
def test_eye_follows_the_file_it_opens(types, state):
    assert ResultDelegate().view_state(_item("i", **types)) == state


def test_eye_opens_small_and_downloaded_images():
    small = _item("small", pan=TIFF)
    small.assets["pan"].raw["proj:shape"] = [800, 1024]
    assert ResultDelegate().view_state(small) == VIEW_READY

    item = _item("i", B4=TIFF, B3=TIFF, B2=TIFF)
    delegate = ResultDelegate()
    _save(item, "B4", "B3")
    assert delegate.view_state(item) == VIEW_DOWNLOAD_FIRST
    _save(item, "B2")
    delegate.reset_view_states()
    assert delegate.view_state(item) == VIEW_READY


@pytest.mark.usefixtures("remote_allowed")
def test_eye_opens_any_image_with_the_option_off():
    assert ResultDelegate().view_state(_item("i", pan=JP2)) == VIEW_READY


def _check(group, key):
    next(b for b, p in group.boxes if key in (p.key, b.text())).setChecked(True)


def test_add_button_needs_every_selected_file(dock):
    item = _item("i", B4=COG, B8=TIFF, notes="text/plain")
    dock.show_details(item)
    details = dock.details
    _check(details.images_group, "B4")
    assert details.add_button.isEnabled()
    _check(details.resources_group, "notes")
    assert details.add_button.isEnabled()
    _check(details.indices_group, "ndvi")  # reads B8
    assert not details.add_button.isEnabled()
    assert "B8" in details.add_button.toolTip()
    assert "B4" not in details.add_button.toolTip()
    assert details.download_button.isEnabled()
    _save(item, "B8")
    details.refresh_actions()
    assert details.add_button.isEnabled()
    assert details.add_button.toolTip() == ""


def test_natural_color_in_details_ignores_the_visual_image(dock, monkeypatch):
    built, opened = [], []
    monkeypatch.setattr(dock, "_add_bands", lambda _i, _p, a: built.append(a))
    monkeypatch.setattr(dock, "load_asset", lambda _i, a: opened.append(a.key))
    item = _item("i", visual=COG, B4=COG, B3=COG, B2=COG)
    dock.add_product(item, recipes.builtin(recipes.RGB, "natural_color"))
    assert [a.key for a in built[0]] == ["B4", "B3", "B2"]
    assert opened == []
    dock.view_item(item)
    assert opened == ["visual"]
    assert len(built) == 1


@pytest.fixture
def queue(dock, monkeypatch):
    """Requests of the downloads, which end only when `finish` is called."""
    requests = {}

    def enqueue(request):
        requests[request.label.split()[-1]] = request
        return True

    def finish(key, *, ok=True):
        request = requests.pop(key)
        if ok:
            request.destination.parent.mkdir(parents=True, exist_ok=True)
            request.destination.write_bytes(b"x")
        result = SimpleNamespace(request=request, ok=ok, denied="", error="failed")
        dock.downloads.finished.emit(result)

    monkeypatch.setattr(dock.downloads, "enqueue", enqueue)
    monkeypatch.setattr(
        dock.downloads, "is_active", lambda k: k in [r.key for r in requests.values()]
    )
    return SimpleNamespace(requests=requests, finish=finish)


@pytest.fixture
def added(dock, monkeypatch):
    """Keys of the files and products added to the map."""
    keys = []
    monkeypatch.setattr(dock, "_add_asset", lambda _i, a, _p: keys.append(a.key))
    monkeypatch.setattr(dock, "add_product", lambda _i, p: keys.append(p.key))
    return keys


def _products():
    return (
        recipes.builtin(recipes.INDEX, "ndvi"),
        recipes.builtin(recipes.RGB, "natural_color"),
    )


def test_download_adds_the_products_and_not_their_bands(dock, queue, added):
    ndvi, natural = _products()
    item = _item("i", B4=TIFF, B3=TIFF, B2=TIFF, B8=TIFF)
    dock.download_selection(item, [item.assets["B8"], ndvi, natural])
    assert sorted(queue.requests) == ["B2", "B3", "B4", "B8"]
    queue.finish("B8")
    assert added == ["B8"]  # also chosen as an image
    queue.finish("B4")  # in both products
    assert added == ["B8", "ndvi"]
    queue.finish("B3")
    queue.finish("B2")
    assert added == ["B8", "ndvi", "natural_color"]


def test_failed_band_drops_only_its_products(dock, queue, added):
    ndvi, natural = _products()
    item = _item("i", B4=TIFF, B3=TIFF, B2=TIFF, B8=TIFF)
    dock.download_selection(item, [ndvi, natural])
    queue.finish("B3", ok=False)
    for key in ("B2", "B4", "B8"):
        queue.finish(key)
    assert added == ["ndvi"]
    assert dock._pending_products == []


def test_slow_cog_offers_only_the_download(dock):
    item = _item("i", visual=COG)
    dock._ask_slow_raster(item, item.assets["visual"], SlowRaster(9000, 9000, 0))
    buttons = [b.text() for b in dock.notice.cards[-1].findChildren(QPushButton)]
    assert "Download" in buttons
    assert "Open remotely" not in buttons


def test_option_is_on_by_default_and_saved():
    key = settings.PREFIX + "map/remoteCogOnly"
    settings.QgsSettings().remove(key)
    dialog = SettingsDialog()
    assert dialog.cog_only_check.isChecked()
    dialog.cog_only_check.setChecked(False)
    dialog.save()
    assert not settings.remote_cog_only()
    dialog.restore_defaults()
    assert dialog.cog_only_check.isChecked()
    settings.QgsSettings().remove(key)
