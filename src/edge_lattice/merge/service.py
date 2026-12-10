"""Common-unit merge and terminal discrepancy reports."""
from collections import Counter
from collections.abc import Iterable
from itertools import pairwise

from ..tiles.contracts import Blueprint, Fragment
from .contracts import Reduction
from .sums import Reducer


def reduce(blueprint: Blueprint, data: Iterable[Fragment]) -> Reduction:
    reduction = Reducer(blueprint)
    for sample in data:
        reduction.include(sample)
    return reduction.result()


def coverage_gaps(result: Reduction, limit: int = 8) -> list[dict]:
    """Locate every tile that cannot be published because cells lack support."""
    gaps = []
    for name, cells in result.by_tile.items():
        missing = [index for index, cell in enumerate(cells) if cell.support == 0]
        if missing:
            gaps.append({"tile": name, "cells": len(missing), "coordinates": missing[:limit],
                         "first": missing[0], "last": missing[-1]})
    return gaps


def support_map(result: Reduction) -> dict:
    support = {}
    for name, cells in result.by_tile.items():
        keys = Counter(cell.support for cell in cells)
        gaps = [index for index, cell in enumerate(cells) if cell.support == 0]
        spans = []
        if gaps:
            start = gaps[0]
            for left, right in pairwise(gaps):
                if right != left + 1:
                    spans.append([start, left + 1])
                    start = right
            spans.append([start, gaps[-1] + 1])
        support[name] = {"levels": {str(level): keys[level] for level in sorted(keys)}, "uncovered": spans}
    return support


def compare(before: Reduction, after: Reduction) -> list[dict]:
    if before.revision != after.revision or before.by_tile.keys() != after.by_tile.keys():
        raise ValueError("reductions belong to incompatible windows")
    differences = []
    for name, previous in before.by_tile.items():
        current = after.by_tile[name]
        if len(current) != len(previous):
            raise ValueError("cannot compare different tile shapes")
        for axis, (a, b) in enumerate(zip(previous, current)):
            if a == b:
                continue
            swing = None if a.mean is None or b.mean is None else str(b.mean - a.mean)
            differences.append({"tile": name, "axis": axis, "support_delta": b.support - a.support,
                                "mean_delta": swing})
    return differences


def replay_cuts(spec: Blueprint, records, cuts: Iterable[int]) -> dict:
    from ..tiles.service import reslice

    baseline = reduce(spec, records)
    outcomes = []
    for width in cuts:
        reshaped = reduce(spec, reslice(records, width))
        changed = compare(baseline, reshaped)
        outcomes.append({"width": width, "equal": not changed, "differences": changed,
                         "active_sources": reshaped.sources})
    return {"revision": spec.revision, "passes": all(outcome["equal"] for outcome in outcomes),
            "outcomes": outcomes}


def tightest_support(result: Reduction) -> list[dict]:
    statuses = []
    for tile, cells in result.by_tile.items():
        minimum = min(cell.support for cell in cells)
        maximum = max(cell.support for cell in cells)
        statuses.append({"tile": tile, "least": minimum, "most": maximum,
                         "least_coordinates": [axis for axis, cell in enumerate(cells) if cell.support == minimum]})
    return statuses


def source_disagreement(spec: Blueprint, records: Iterable[Fragment]) -> list[dict]:
    observed = {shape.key: {} for shape in spec.shapes}
    for item in records:
        tile = observed[item.tile]
        for index, value in item.valid():
            low, high = tile.get(index, (value, value))
            tile[index] = min(low, value), max(high, value)
    result = []
    for key, tile in observed.items():
        for index, (low, high) in sorted(tile.items()):
            if low != high:
                result.append({"tile": key, "cell": index, "min": str(low), "max": str(high)})
    return result


def exact_mass_balance(result: Reduction) -> dict:
    summary = {}
    for tile, cells in result.by_tile.items():
        negative = 0
        positive = 0
        zero = 0
        unknown = 0
        for cell in cells:
            if cell.support == 0:
                unknown += 1
            elif cell.weighted > 0:
                positive += 1
            elif cell.weighted < 0:
                negative += 1
            else:
                zero += 1
        summary[tile] = {"positive": positive, "negative": negative, "zero": zero, "uncovered": unknown,
                         "total_support": sum(cell.support for cell in cells)}
    return summary
