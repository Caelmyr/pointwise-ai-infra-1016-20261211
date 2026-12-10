"""Sharding equivalence replay and scaling measurements."""
import random
from fractions import Fraction
from statistics import quantiles
from time import perf_counter_ns
import tracemalloc

from .merge.service import reduce
from .tiles.contracts import Blueprint, Fragment, Shape


def build(size, stride, workers):
    shapes = tuple(Shape(f"block-{i}", width, Fraction(16), i == 0)
                   for i, width in enumerate(range_widths(size)))
    model = Blueprint("anchor", shapes, sum(shape.length for shape in shapes))
    frames = []
    for slot in shapes:
        for rank in range(workers):
            for a in range(0, slot.length, stride):
                b = min(slot.length, a + stride)
                features = tuple((i * (rank + 1)) % 17 - 8 for i in range(a, b))
                frames.append(Fragment(f"worker-{rank}", slot.key, a, rank % 2, rank + 1, features, "anchor"))
    return model, frames


def range_widths(size):
    remaining = size
    while remaining:
        chunk = min(remaining, 113)
        remaining -= chunk
        yield chunk


def bench(cells, trials):
    if not 1 <= cells <= 32000 or not 2 <= trials <= 40:
        raise ValueError("benchmark size or trials outside bounds")
    model, blocks = build(cells, 17, 2)
    spent = []
    tracemalloc.start()
    try:
        for _ in range(trials):
            start = perf_counter_ns()
            numeric = reduce(model, blocks)
            numeric.to_vectors()
            spent.append((perf_counter_ns() - start) / 1e6)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {"cells": cells, "trials": trials, "cells_per_second": 1000 * cells * trials / sum(spent),
            "p95_ms": quantiles(spent, n=100, method="inclusive")[94], "peak_bytes": peak}


def fuzz(rounds, seed):
    if not 1 <= rounds <= 1000:
        raise ValueError("rounds outside bounds")
    rng = random.Random(seed)
    for _ in range(rounds):
        size = rng.randint(1, 129)
        model, original = build(size, 1, 3)
        _, cut = build(size, rng.randint(2, 19), 3)
        cut.extend(rng.choices(cut, k=3))
        rng.shuffle(cut)
        if reduce(model, original).by_tile != reduce(model, cut).by_tile:
            raise ValueError("reduction changed under arbitrary cuts and retries")
    return {"rounds": rounds, "seed": seed, "equivalent": True}
