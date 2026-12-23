# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Collection queryables and the filter conditions built from them."""

import operator
from dataclasses import dataclass
from typing import Any

from qgis.core import QgsFeedback

from emi_stac.models.collection import Collection
from emi_stac.models.search_params import Condition
from emi_stac.utils.authentication import ConnectionAuth
from emi_stac.utils.network import StacError, request_json

STRING = "string"
NUMBER = "number"
INTEGER = "integer"
BOOLEAN = "boolean"
KINDS = (STRING, NUMBER, INTEGER, BOOLEAN)

# Already in the search panel, or not a plain value.
SKIPPED = {
    "id",
    "collection",
    "geometry",
    "datetime",
    "start_datetime",
    "end_datetime",
    "eo:cloud_cover",
}
# Fields some catalogs describe only by a $ref to their extension schema.
KNOWN_KINDS = {
    "sat:relative_orbit": INTEGER,
    "sat:absolute_orbit": INTEGER,
    "eo:snow_cover": NUMBER,
    "view:off_nadir": NUMBER,
    "view:sun_azimuth": NUMBER,
    "view:sun_elevation": NUMBER,
}
# Answers of a catalog without queryables; other errors may be temporary.
UNSUPPORTED_STATUSES = (400, 404, 405, 501)
QUERYABLES_RELS = ("http://www.opengis.net/def/rel/ogc/1.0/queryables", "queryables")

# CQL2 operators; strings and lists only compare for equality.
OPERATORS = ("=", "<>", "<", "<=", ">", ">=")
EQUALITY = ("=", "<>")
COMPARE = {
    "=": operator.eq,
    "<>": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}
QUERY_OPERATORS = {
    "=": "eq",
    "<>": "neq",
    "<": "lt",
    "<=": "lte",
    ">": "gt",
    ">=": "gte",
}


@dataclass(frozen=True)
class Queryable:
    name: str
    title: str
    kind: str
    choices: tuple = ()
    minimum: float | None = None
    maximum: float | None = None

    @property
    def operators(self) -> tuple[str, ...]:
        if self.kind in (NUMBER, INTEGER) and not self.choices:
            return OPERATORS
        return EQUALITY


def condition_to_dict(condition: Condition) -> dict:
    return {"name": condition.name, "op": condition.op, "value": condition.value}


def condition_from_dict(data: dict) -> Condition | None:
    try:
        condition = Condition(str(data["name"]), str(data["op"]), data["value"])
    except (KeyError, TypeError):
        return None
    return condition if condition.op in OPERATORS else None


def _kind(name: str, schema: dict) -> str:
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), None)
    if kind is None and "$ref" in schema:
        kind = KNOWN_KINDS.get(name)
    if kind is None and schema.get("enum"):
        kind = STRING
    return kind if kind in KINDS else ""


def parse_queryables(schema: dict) -> list[Queryable]:
    """Plain fields a user can filter on, sorted by title."""
    found = []
    for name, field_schema in (schema.get("properties") or {}).items():
        if name in SKIPPED or not isinstance(field_schema, dict):
            continue
        if field_schema.get("format") in ("date-time", "date"):
            continue
        kind = _kind(name, field_schema)
        if not kind:
            continue
        choices = tuple(v for v in field_schema.get("enum") or [] if v is not None)
        if kind == BOOLEAN:
            choices = (True, False)
        found.append(
            Queryable(
                name=name,
                title=str(field_schema.get("title") or name),
                kind=kind,
                choices=choices,
                minimum=field_schema.get("minimum"),
                maximum=field_schema.get("maximum"),
            )
        )
    return sorted(found, key=lambda q: q.title.lower())


def queryables_url(collection: Collection) -> str:
    for link in collection.links:
        if link.rel in QUERYABLES_RELS:
            return link.href
    return collection.url.rstrip("/") + "/queryables" if collection.url else ""


def fetch_queryables(
    url: str, auth: ConnectionAuth, feedback: QgsFeedback | None = None
) -> list[Queryable]:
    """Empty when the catalog does not publish queryables."""
    if not url:
        return []
    try:
        schema = request_json(url, auth, feedback=feedback)
    except StacError as exc:
        if exc.status in UNSUPPORTED_STATUSES:
            return []
        raise
    return parse_queryables(schema) if isinstance(schema, dict) else []


# filter encodings


def _text_value(value: Any) -> str:
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return f"{value:g}" if isinstance(value, float) else str(value)
    return "'" + str(value).replace("'", "''") + "'"


def cql2_text(conditions: list[Condition]) -> str:
    return " AND ".join(f"{c.name} {c.op} {_text_value(c.value)}" for c in conditions)


def cql2_json(conditions: list[Condition]) -> dict:
    parts = [{"op": c.op, "args": [{"property": c.name}, c.value]} for c in conditions]
    return parts[0] if len(parts) == 1 else {"op": "and", "args": parts}


def query_extension(conditions: list[Condition]) -> dict:
    query: dict[str, dict] = {}
    for c in conditions:
        query.setdefault(c.name, {})[QUERY_OPERATORS[c.op]] = c.value
    return query


def matches(properties: dict, condition: Condition) -> bool:
    """Local check; items without the property are kept."""
    value = properties.get(condition.name)
    if value is None:
        return True
    try:
        return bool(COMPARE[condition.op](value, condition.value))
    except TypeError:
        return True
