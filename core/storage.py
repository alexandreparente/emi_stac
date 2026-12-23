# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""STAC storage extension: where an s3:// asset lives and how GDAL reads it.

v1 puts storage:platform, storage:region and storage:requester_pays on the
item or the asset; v2 lists storage:schemes in the item and points to them
with storage:refs in each asset.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from emi_stac.models.asset import Asset
from emi_stac.models.item import Item
from emi_stac.utils.authentication import GDAL_TIMEOUTS, S3Keys

try:
    from osgeo import gdal
except ImportError:  # pragma: no cover
    gdal = None

AWS_S3 = "aws-s3"
CUSTOM_S3 = "custom-s3"


@dataclass(frozen=True)
class Storage:
    kind: str = AWS_S3
    platform: str = ""  # "AWS" (v1) or an endpoint URL template (v2)
    region: str = ""
    requester_pays: bool = False
    title: str = ""

    @property
    def endpoint(self) -> str:
        """Host of a custom S3 service, e.g. eodata.dataspace.copernicus.eu."""
        if self.kind != CUSTOM_S3 or "://" not in self.platform:
            return ""
        return urlsplit(self.platform.replace("{bucket}.", "")).netloc

    @property
    def https(self) -> bool:
        return not self.platform.startswith("http://")


def _scheme(item: Item, asset: Asset) -> dict | None:
    schemes = item.properties.get("storage:schemes")
    refs = asset.raw.get("storage:refs")
    if not isinstance(schemes, dict) or not isinstance(refs, list):
        return None
    return next((schemes[r] for r in refs if isinstance(schemes.get(r), dict)), None)


def asset_storage(item: Item, asset: Asset) -> Storage | None:
    """Storage of an s3:// asset, None when the item does not tell."""
    if not asset.href.startswith("s3://"):
        return None
    scheme = _scheme(item, asset)
    if scheme is not None:
        return Storage(
            kind=str(scheme.get("type") or AWS_S3),
            platform=str(scheme.get("platform") or ""),
            region=str(scheme.get("region") or ""),
            requester_pays=bool(scheme.get("requester_pays")),
            title=str(scheme.get("title") or ""),
        )
    fields = {}
    for name in ("platform", "region", "requester_pays"):
        key = f"storage:{name}"
        value = asset.raw.get(key, item.properties.get(key))
        if value is not None:
            fields[name] = value
    if not fields:
        return None
    platform = str(fields.get("platform") or "")
    return Storage(
        kind=AWS_S3 if platform.upper() in ("", "AWS") else platform.lower(),
        platform=platform,
        region=str(fields.get("region") or ""),
        requester_pays=bool(fields.get("requester_pays")),
    )


def aws_credentials_set() -> bool:
    """Whether GDAL can sign S3 requests: keys, a profile or a credentials file."""
    if gdal is None:
        return False

    def option(name: str) -> str:
        return gdal.GetConfigOption(name) or os.environ.get(name) or ""

    if option("AWS_ACCESS_KEY_ID") and option("AWS_SECRET_ACCESS_KEY"):
        return True
    if option("AWS_PROFILE") or option("AWS_DEFAULT_PROFILE"):
        return True
    path = option("CPL_AWS_CREDENTIALS_FILE") or str(
        Path.home() / ".aws" / "credentials"
    )
    return Path(path).is_file()


def needs_credentials(storage: Storage | None, keys: S3Keys | None = None) -> bool:
    """A requester pays bucket with no AWS credentials set: it will be refused."""
    if storage is None or not storage.requester_pays or keys is not None:
        return False
    return not aws_credentials_set()


def _custom_endpoint_set() -> bool:
    endpoint = (gdal.GetConfigOption("AWS_S3_ENDPOINT") if gdal else None) or ""
    return bool(endpoint) and "amazonaws.com" not in endpoint


def bucket_prefix(href: str) -> str:
    bucket = href.removeprefix("s3://").split("/", 1)[0]
    return f"/vsis3/{bucket}/"


def storage_options(
    storage: Storage, *, signed: bool, keys: S3Keys | None = None
) -> dict[str, str]:
    """GDAL options for the bucket only, so other buckets keep theirs.

    keys come from the "AWS S3" authentication of the connection; they
    replace the global AWS variables for this bucket.
    """
    options: dict[str, str] = {}
    if keys is not None:
        options["AWS_ACCESS_KEY_ID"] = keys.access_key
        options["AWS_SECRET_ACCESS_KEY"] = keys.secret_key
        signed = True
    region = storage.region or (keys.region if keys else "")
    if region:
        options["AWS_REGION"] = region
    if storage.requester_pays:
        options["AWS_REQUEST_PAYER"] = "requester"
    if storage.kind == CUSTOM_S3 and storage.endpoint:
        options["AWS_S3_ENDPOINT"] = storage.endpoint
        options["AWS_HTTPS"] = "YES" if storage.https else "NO"
        options["AWS_VIRTUAL_HOSTING"] = (
            "TRUE" if "{bucket}" in storage.platform else "FALSE"
        )
    elif storage.kind == AWS_S3 and _custom_endpoint_set():
        # An endpoint set for another provider must not apply here.
        host = f"s3.{region}.amazonaws.com" if region else "s3.amazonaws.com"
        options["AWS_S3_ENDPOINT"] = host
    if not signed and not storage.requester_pays:
        options["AWS_NO_SIGN_REQUEST"] = "YES"
    return options


# Every option storage_options may set on a bucket.
BUCKET_OPTIONS = (
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_REGION",
    "AWS_REQUEST_PAYER",
    "AWS_S3_ENDPOINT",
    "AWS_HTTPS",
    "AWS_VIRTUAL_HOSTING",
    "AWS_NO_SIGN_REQUEST",
)
# Bucket prefix -> storage and options in use, kept in memory only.
_applied: dict[str, tuple[Storage, dict[str, str]]] = {}


def apply_storage(
    item: Item, asset: Asset, keys: S3Keys | None = None
) -> Storage | None:
    """Scopes the storage options to the asset bucket; returns the storage.

    An s3:// asset the item says nothing about uses what is known of its
    bucket, or plain AWS when there are keys.
    """
    if gdal is None or not asset.href.startswith("s3://"):
        return asset_storage(item, asset)
    prefix = bucket_prefix(asset.href)
    for key, value in GDAL_TIMEOUTS.items():
        gdal.SetPathSpecificOption(prefix, key, value)
    known, previous = _applied.get(prefix, (None, None))
    storage = asset_storage(item, asset) or known
    if storage is None:
        if keys is None:
            return None
        storage = Storage()
    options = storage_options(storage, signed=aws_credentials_set(), keys=keys)
    for key in BUCKET_OPTIONS:
        # None drops what older credentials left on the bucket.
        gdal.SetPathSpecificOption(prefix, key, options.get(key))
    if options != previous:
        # GDAL remembers refused files and would not ask for them again.
        gdal.VSICurlPartialClearCache(prefix)
    _applied[prefix] = (storage, options)
    return storage
