"""Logical evidence aggregated in exact common units."""
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class Cell:
    weighted: Fraction
    support: int

    @property
    def mean(self):
        if self.support == 0:
            return None
        return self.weighted / self.support


@dataclass(frozen=True)
class Reduction:
    revision: str
    by_tile: dict[str, tuple[Cell, ...]]
    duplicates: int
    masked: int
    sources: dict[str, int]
    ignored: int = 0

    def to_vectors(self) -> dict[str, tuple[Fraction, ...]]:
        vectors = {}
        for name, cells in self.by_tile.items():
            if missing := [index for index, cell in enumerate(cells) if cell.support == 0]:
                raise ValueError(f"missing support for {name} at {missing[:8]}")
            vectors[name] = tuple(cell.mean for cell in cells)
        return vectors

    def as_dict(self) -> dict:
        totals = {}
        for name, cells in self.by_tile.items():
            totals[name] = [{"support": cell.support, "weighted": str(cell.weighted),
                             "mean": None if cell.mean is None else str(cell.mean)} for cell in cells]
        return {"revision": self.revision, "cells": totals, "duplicates": self.duplicates,
                "masked": self.masked, "ignored": self.ignored, "sources": self.sources}
