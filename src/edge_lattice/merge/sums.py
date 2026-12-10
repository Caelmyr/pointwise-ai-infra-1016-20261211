"""Deduplicate logical cells across arbitrary physical tile boundaries."""
from collections import Counter
from fractions import Fraction

from ..tiles.contracts import Blueprint, Fragment
from .contracts import Cell, Reduction


class Reducer:
    def __init__(self, blueprint: Blueprint):
        self.blueprint = blueprint
        self.weights = {shape.key: [0] * shape.length for shape in blueprint.shapes}
        self.sums = {shape.key: [Fraction()] * shape.length for shape in blueprint.shapes}
        self.seen: dict[tuple[str, str, int], tuple[Fraction, int]] = {}
        self.sources: Counter = Counter()
        self.duplicates = 0
        self.masked = 0
        self.ignored = 0

    def include(self, item: Fragment) -> None:
        if item.tile not in self.sums:
            raise ValueError(f"fragment for unknown tile: {item.tile}")
        if item.base != self.blueprint.revision:
            span = (item.offset, item.offset + len(item.data))
            if all(code is None for code in item.data):
                self.ignored += 1
                return
            raise ValueError(
                f"fragment base {item.base!r} does not match blueprint {self.blueprint.revision!r} "
                f"for {item.source}/{item.tile} at cells {span[0]}..{span[1]}"
            )
        sums = self.sums[item.tile]
        weights = self.weights[item.tile]
        if item.offset + len(item.data) > len(sums):
            raise ValueError(f"fragment exceeds tile {item.tile}")
        admitted = []
        duplicates = 0
        for index, value in item.valid():
            key = item.source, item.tile, index
            entry = value, item.support
            if key in self.seen:
                if self.seen[key] != entry:
                    raise ValueError(f"conflicting retry for {item.source}/{item.tile}/{index}")
                duplicates += 1
            else:
                admitted.append((key, entry))
        for key, entry in admitted:
            index = key[2]
            value, support = entry
            sums[index] += value * support
            weights[index] += support
            self.seen[key] = entry
        self.sources[item.source] += len(admitted)
        self.duplicates += duplicates
        self.masked += sum(value is None for value in item.data)

    def result(self) -> Reduction:
        tiles = {}
        for name, values in self.sums.items():
            tiles[name] = tuple(Cell(total, mass) for total, mass in zip(values, self.weights[name]))
        return Reduction(self.blueprint.revision, tiles, self.duplicates, self.masked,
                         dict(sorted(self.sources.items())), self.ignored)