"""File ingress and per-source layout inspection."""
import json
from collections import defaultdict
from pathlib import Path

from .contracts import MAX_RECORDS, Blueprint, Fragment
from .parse import name, number, parse_blueprint, parse_fragment


def blueprint(file: Path) -> Blueprint:
    return parse_blueprint(json.loads(file.read_text(encoding="utf-8")))


def fragments(file: Path):
    with file.open(encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if line_no > MAX_RECORDS:
                raise ValueError("fragment file exceeds record bound")
            if not line.strip():
                continue
            try:
                yield parse_fragment(json.loads(line))
            except ValueError as exc:
                raise ValueError(f"fragment line {line_no}: {exc}") from exc


def source_inventory(records) -> dict:
    by_source = defaultdict(lambda: {"produced": 0, "masked": 0, "bases": set(), "tiles": set()})
    for fragment in records:
        stats = by_source[fragment.source]
        stats["bases"].add(fragment.base)
        stats["tiles"].add(fragment.tile)
        stats["masked"] += sum(code is None for code in fragment.data)
        stats["produced"] += sum(code is not None for code in fragment.data)
    return {source: {**stats, "bases": sorted(stats["bases"]), "tiles": sorted(stats["tiles"])}
            for source, stats in sorted(by_source.items())}


def check_seed(spec: Blueprint, obj) -> dict[str, tuple]:
    if not isinstance(obj, dict) or set(obj) != {shape.key for shape in spec.shapes}:
        raise ValueError("seed must name every tile once")
    checked = {}
    for shape in spec.shapes:
        values = obj[shape.key]
        if not isinstance(values, list) or len(values) != shape.length:
            raise ValueError(f"wrong seed shape for {shape.key}")
        checked[shape.key] = tuple(number(value, "seed cell") for value in values)
    return checked


def reslice(records, length: int):
    if type(length) is not int or length < 1:
        raise ValueError("output fragment width must be positive")
    for frame in records:
        for index in range(0, len(frame.data), length):
            yield Fragment(frame.source, frame.tile, frame.offset + index, frame.shift,
                           frame.support, frame.data[index:index + length], frame.base)


def revision_layout(records) -> dict:
    revisions = defaultdict(lambda: defaultdict(lambda: {"frames": 0, "active_cells": 0, "masked_cells": 0}))
    for fragment in records:
        entry = revisions[fragment.base][fragment.tile]
        entry["frames"] += 1
        active = sum(value is not None for value in fragment.data)
        entry["active_cells"] += active
        entry["masked_cells"] += len(fragment.data) - active
    return {key: dict(sorted(layout.items())) for key, layout in sorted(revisions.items())}
