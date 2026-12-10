"""Strict data contract for trainer and release blueprint boundaries."""
from fractions import Fraction
import re

from .contracts import Blueprint, Fragment, MAX_TILES, MAX_WIDTH, Shape

_KEY = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}\Z")


def name(value, label):
    if not isinstance(value, str) or not _KEY.fullmatch(value) or value in (".", ".."):
        raise ValueError(f"bad {label}")
    return value


def integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{label} outside allowed range")
    return value


def number(value, label):
    if type(value) not in (int, str) or len(str(value)) > 48:
        raise ValueError(f"invalid {label}")
    try:
        return Fraction(value)
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"invalid {label}") from exc


def parse_blueprint(obj) -> Blueprint:
    if not isinstance(obj, dict):
        raise ValueError("blueprint must be an object")
    revision = name(obj.get("revision"), "base revision")
    budget = integer(obj.get("payload_budget"), 1, 4 * MAX_TILES * MAX_WIDTH, "payload budget")
    rows = obj.get("tiles")
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_TILES:
        raise ValueError("blueprint requires at least one tile")
    keys = set()
    shapes = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("tile must be an object")
        key = name(row.get("key"), "tile name")
        length = integer(row.get("length"), 1, MAX_WIDTH, "tile length")
        tolerance = number(row.get("tolerance"), "tolerance")
        fine = row.get("fine", False)
        if key in keys or tolerance < 0 or type(fine) is not bool:
            raise ValueError(f"invalid tile specification: {key}")
        keys.add(key)
        shapes.append(Shape(key, length, tolerance, fine))
    return Blueprint(revision, tuple(sorted(shapes, key=lambda row: row.key)), budget)


def parse_fragment(obj) -> Fragment:
    if not isinstance(obj, dict):
        raise ValueError("fragment must be an object")
    source = name(obj.get("source"), "source id")
    tile = name(obj.get("tile"), "tile name")
    base = name(obj.get("base"), "base revision")
    offset = integer(obj.get("offset"), 0, MAX_WIDTH - 1, "cell offset")
    cells = obj.get("codes")
    if not isinstance(cells, list) or not 1 <= len(cells) <= MAX_WIDTH - offset:
        raise ValueError("fragment codes outside cell bounds")
    codes = tuple(None if cell is None else integer(cell, -32768, 32767, "cell code") for cell in cells)
    shift = integer(obj.get("shift"), -16, 16, "shift")
    support = integer(obj.get("support"), 1, 1 << 24, "support")
    return Fragment(source, tile, offset, shift, support, codes, base)
