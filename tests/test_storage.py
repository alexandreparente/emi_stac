# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

import pytest
from osgeo import gdal
from qgis.testing.mocked import get_iface

from emi_stac.core import storage
from emi_stac.core.storage import (
    AWS_S3,
    CUSTOM_S3,
    apply_storage,
    asset_storage,
    needs_credentials,
    storage_options,
)
from emi_stac.models.item import Item
from emi_stac.ui.dock_widget import EmiStacDock

LANDSAT = {
    "id": "LC09",
    "collection": "landsat-c2-l2",
    "properties": {"datetime": "2026-12-17T10:00:00Z"},
    "assets": {
        "red": {
            "href": "s3://usgs-landsat/collection02/B4.TIF",
            "type": "image/tiff; application=geotiff; profile=cloud-optimized",
            "storage:platform": "AWS",
            "storage:region": "us-west-2",
            "storage:requester_pays": True,
        },
        "thumbnail": {"href": "https://landsatlook.usgs.gov/a.jpg"},
    },
}
COPERNICUS = {
    "id": "S2B",
    "collection": "sentinel-2-l2a",
    "properties": {
        "datetime": "2026-12-19T10:00:00Z",
        "storage:schemes": {
            "cdse-s3": {
                "type": "custom-s3",
                "title": "Copernicus Data Space Ecosystem S3",
                "platform": "https://eodata.dataspace.copernicus.eu",
                "requester_pays": False,
            }
        },
    },
    "assets": {
        "B04_10m": {
            "href": "s3://eodata/Sentinel-2/B04_10m.jp2",
            "storage:refs": ["cdse-s3"],
        }
    },
}


@pytest.fixture(autouse=True)
def clean_buckets():
    yield
    storage._applied.clear()
    for bucket in ("eodata", "usgs-landsat"):
        gdal.ClearPathSpecificOptions(f"/vsis3/{bucket}/")


def test_v1_fields_on_the_asset():
    item = Item.from_dict(LANDSAT)
    found = asset_storage(item, item.assets["red"])
    assert found.kind == AWS_S3
    assert found.region == "us-west-2"
    assert found.requester_pays
    assert asset_storage(item, item.assets["thumbnail"]) is None  # not s3://
    options = storage_options(found, signed=True)
    assert options == {"AWS_REGION": "us-west-2", "AWS_REQUEST_PAYER": "requester"}


def test_v1_fields_on_the_item():
    data = {
        **LANDSAT,
        "properties": {**LANDSAT["properties"], "storage:region": "eu-central-1"},
        "assets": {"b": {"href": "s3://bucket/b.tif"}},
    }
    item = Item.from_dict(data)
    assert asset_storage(item, item.assets["b"]).region == "eu-central-1"
    unknown = Item.from_dict({**data, "properties": {}})
    assert asset_storage(unknown, unknown.assets["b"]) is None


def test_v2_schemes_and_custom_endpoint():
    item = Item.from_dict(COPERNICUS)
    found = asset_storage(item, item.assets["B04_10m"])
    assert found.kind == CUSTOM_S3
    assert found.title == "Copernicus Data Space Ecosystem S3"
    assert found.endpoint == "eodata.dataspace.copernicus.eu"
    assert storage_options(found, signed=True) == {
        "AWS_S3_ENDPOINT": "eodata.dataspace.copernicus.eu",
        "AWS_HTTPS": "YES",
        "AWS_VIRTUAL_HOSTING": "FALSE",
    }
    # Without credentials, a bucket that is not requester pays is read unsigned.
    assert storage_options(found, signed=False)["AWS_NO_SIGN_REQUEST"] == "YES"


def test_aws_bucket_keeps_aws_when_another_endpoint_is_set():
    item = Item.from_dict(LANDSAT)
    found = asset_storage(item, item.assets["red"])
    gdal.SetConfigOption("AWS_S3_ENDPOINT", "eodata.dataspace.copernicus.eu")
    try:
        options = storage_options(found, signed=True)
    finally:
        gdal.SetConfigOption("AWS_S3_ENDPOINT", None)
    assert options["AWS_S3_ENDPOINT"] == "s3.us-west-2.amazonaws.com"


def test_apply_storage_scopes_the_options_to_the_bucket(monkeypatch):
    monkeypatch.setattr(storage, "aws_credentials_set", lambda: False)
    item = Item.from_dict(COPERNICUS)
    apply_storage(item, item.assets["B04_10m"])
    path = "/vsis3/eodata/Sentinel-2/B04_10m.jp2"
    assert gdal.GetPathSpecificOption(path, "AWS_S3_ENDPOINT", None) == (
        "eodata.dataspace.copernicus.eu"
    )
    other = "/vsis3/usgs-landsat/B4.TIF"
    assert gdal.GetPathSpecificOption(other, "AWS_S3_ENDPOINT", None) is None


def test_needs_credentials(monkeypatch):
    item = Item.from_dict(LANDSAT)
    found = asset_storage(item, item.assets["red"])
    monkeypatch.setattr(storage, "aws_credentials_set", lambda: False)
    assert needs_credentials(found)
    assert not needs_credentials(None)
    monkeypatch.setattr(storage, "aws_credentials_set", lambda: True)
    assert not needs_credentials(found)


def test_aws_credentials_set(monkeypatch, tmp_path):
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("AWS_DEFAULT_PROFILE", raising=False)
    monkeypatch.setenv("CPL_AWS_CREDENTIALS_FILE", str(tmp_path / "none"))
    assert not storage.aws_credentials_set()
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "a")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "b")
    assert storage.aws_credentials_set()


@pytest.fixture
def dock():
    widget = EmiStacDock(get_iface())
    yield widget
    widget.shutdown()
    widget.deleteLater()


def test_requester_pays_warns_before_opening(dock, monkeypatch):
    monkeypatch.setattr(storage, "aws_credentials_set", lambda: False)
    started = []
    monkeypatch.setattr(dock.registry, "start", lambda task: started.append(task))
    item = Item.from_dict(LANDSAT)
    dock._add_asset(item, item.assets["red"])
    assert started == []
    from qgis.PyQt.QtWidgets import QPushButton

    card = dock.notice.cards[-1]
    assert "red" in card.text.text()
    assert "Edit connection" in [b.text() for b in card.findChildren(QPushButton)]

    assert dock.download_selection(item, [item.assets["red"]], to_cache=True) == []
    assert "download" in dock.notice.cards[-1].text.text()

    monkeypatch.setattr(storage, "aws_credentials_set", lambda: True)
    dock._add_asset(item, item.assets["red"])
    assert len(started) == 1


@pytest.fixture
def s3_auth_cfg():
    from qgis.core import QgsApplication, QgsAuthMethodConfig

    manager = QgsApplication.authManager()
    manager.setMasterPassword("emistac", True)
    config = QgsAuthMethodConfig("AWSS3")
    config.setName("cdse")
    config.setConfig("username", "AKIACDSE")
    config.setConfig("password", "secret")
    config.setConfig("region", "default")
    manager.storeAuthenticationConfig(config)
    yield config.id()
    manager.removeAuthenticationConfig(config.id())


def test_connection_s3_keys_go_to_the_bucket(s3_auth_cfg, monkeypatch):
    from qgis.PyQt.QtCore import QUrl
    from qgis.PyQt.QtNetwork import QNetworkRequest

    from emi_stac.utils.authentication import (
        ConnectionAuth,
        apply_request_auth,
        is_s3_auth,
        s3_keys,
    )

    auth = ConnectionAuth(auth_cfg=s3_auth_cfg)
    assert is_s3_auth(s3_auth_cfg)
    keys = s3_keys(auth)
    assert keys.access_key == "AKIACDSE"
    assert keys.secret_key == "secret"
    # STAC requests are not signed with the S3 keys.
    request = apply_request_auth(QNetworkRequest(QUrl("https://x.org/v1")), auth)
    assert not request.hasRawHeader(b"Authorization")

    monkeypatch.setattr(storage, "aws_credentials_set", lambda: False)
    item = Item.from_dict(COPERNICUS)
    apply_storage(item, item.assets["B04_10m"], keys)
    path = "/vsis3/eodata/Sentinel-2/B04_10m.jp2"
    assert gdal.GetPathSpecificOption(path, "AWS_ACCESS_KEY_ID", None) == "AKIACDSE"
    assert gdal.GetPathSpecificOption(path, "AWS_NO_SIGN_REQUEST", None) is None
    other = "/vsis3/usgs-landsat/B4.TIF"
    assert gdal.GetPathSpecificOption(other, "AWS_ACCESS_KEY_ID", None) is None

    landsat = Item.from_dict(LANDSAT)
    paid = asset_storage(landsat, landsat.assets["red"])
    assert needs_credentials(paid)
    assert not needs_credentials(paid, keys)


def test_changed_keys_replace_the_bucket_options(monkeypatch):
    from emi_stac.utils.authentication import S3Keys

    monkeypatch.setattr(storage, "aws_credentials_set", lambda: False)
    cleared = []
    monkeypatch.setattr(gdal, "VSICurlPartialClearCache", cleared.append)
    item = Item.from_dict(COPERNICUS)

    def bucket_options(keys):
        cleared.clear()
        apply_storage(item, item.assets["B04_10m"], keys)
        names = ("AWS_NO_SIGN_REQUEST", "AWS_ACCESS_KEY_ID")
        path = "/vsis3/eodata/Sentinel-2/B04_10m.jp2"
        return [gdal.GetPathSpecificOption(path, name, None) for name in names]

    prefix = ["/vsis3/eodata/"]
    assert bucket_options(None) == ["YES", None]
    assert bucket_options(S3Keys("WRONG", "x")) == [None, "WRONG"]
    assert cleared == prefix
    assert bucket_options(S3Keys("RIGHT", "x")) == [None, "RIGHT"]
    assert cleared == prefix
    assert bucket_options(S3Keys("RIGHT", "x")) == [None, "RIGHT"]
    assert cleared == []
    assert bucket_options(None) == ["YES", None]
    assert cleared == prefix


def test_keys_are_removed_from_a_bucket_the_item_does_not_describe(monkeypatch):
    from emi_stac.utils.authentication import S3Keys

    monkeypatch.setattr(storage, "aws_credentials_set", lambda: False)
    item = Item.from_dict(
        {
            "id": "x",
            "assets": {"a": {"href": "s3://eodata/a.tif", "type": "image/tiff"}},
        }
    )
    assert apply_storage(item, item.assets["a"]) is None
    apply_storage(item, item.assets["a"], S3Keys("KEY", "x"))
    apply_storage(item, item.assets["a"])
    path = "/vsis3/eodata/a.tif"
    assert gdal.GetPathSpecificOption(path, "AWS_ACCESS_KEY_ID", None) is None
    assert gdal.GetPathSpecificOption(path, "AWS_NO_SIGN_REQUEST", None) == "YES"


@pytest.fixture
def stac_connection():
    from qgis.core import QgsStacConnection

    def store(auth_cfg=""):
        data = QgsStacConnection.Data()
        data.url = "https://stac.example.org/v1"
        data.authCfg = auth_cfg
        QgsStacConnection.addConnection("emistac-test", data)

    store()
    yield store
    QgsStacConnection("emistac-test").remove("emistac-test")


def test_new_authentication_reaches_listed_items(
    dock, monkeypatch, stac_connection, s3_auth_cfg
):
    from emi_stac.core.connections import connection_info

    monkeypatch.setattr(storage, "aws_credentials_set", lambda: False)
    monkeypatch.setattr(dock.registry, "start", lambda _task: None)
    dock.session.connection = connection_info("emistac-test")
    item = Item.from_dict(COPERNICUS)
    path = "/vsis3/eodata/Sentinel-2/B04_10m.jp2"
    dock._refused(item, [item.assets["B04_10m"]])
    assert gdal.GetPathSpecificOption(path, "AWS_NO_SIGN_REQUEST", None) == "YES"

    stac_connection(s3_auth_cfg)
    dock._refused(item, [item.assets["B04_10m"]])
    assert gdal.GetPathSpecificOption(path, "AWS_NO_SIGN_REQUEST", None) is None
    assert gdal.GetPathSpecificOption(path, "AWS_ACCESS_KEY_ID", None) == "AKIACDSE"


def test_requester_pays_opens_with_connection_keys(dock, monkeypatch, s3_auth_cfg):
    from emi_stac.core.connections import ConnectionInfo
    from emi_stac.utils.authentication import ConnectionAuth

    monkeypatch.setattr(storage, "aws_credentials_set", lambda: False)
    connection = ConnectionInfo("es", "https://es", ConnectionAuth(s3_auth_cfg))
    monkeypatch.setattr(dock.session, "connection", connection)
    started = []
    monkeypatch.setattr(dock.registry, "start", lambda task: started.append(task))
    item = Item.from_dict(LANDSAT)
    dock._add_asset(item, item.assets["red"])
    assert len(started) == 1
    path = "/vsis3/usgs-landsat/collection02/B4.TIF"
    assert gdal.GetPathSpecificOption(path, "AWS_REQUEST_PAYER", None) == "requester"
    assert gdal.GetPathSpecificOption(path, "AWS_ACCESS_KEY_ID", None) == "AKIACDSE"
