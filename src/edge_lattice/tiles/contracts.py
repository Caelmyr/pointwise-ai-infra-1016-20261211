"""Vocabulary for checkpoint tiles produced by partitioned embedding jobs."""
from dataclasses import dataclass
from fractions import Fraction


MAX_WIDTH = 4096
MAX_TILES = 1024
MAX_RECORDS = 1_000_000


@dataclass(frozen=True)
class Shape:
    key: str
    length: int
    tolerance: Fraction
    fine: bool


@dataclass(frozen=True)
class Blueprint:
    revision: str
    shapes: tuple[Shape, ...]
    payload_budget: int

    @property
    def cells(self) -> int:
        return sum(shape.length for shape in self.shapes)

    def shape(self, key: str) -> Shape:
        for shape in self.shapes:
            if shape.key == key:
                return shape
        raise ValueError(f"unknown tile: {key}")

    def as_dict(self) -> dict:
        return {"revision": self.revision, "payload_budget": self.payload_budget,
                "tiles": [{"key": shape.key, "length": shape.length, "tolerance": str(shape.tolerance),
                           "fine": shape.fine} for shape in self.shapes]}


@dataclass(frozen=True)
class Fragment:
    source: str
    tile: str
    offset: int
    shift: int
    support: int
    data: tuple[int | None, ...]
    base: str

    def valid(self):
        unit = Fraction(2) ** self.shift
        for index, code in enumerate(self.data):
            if code is not None:
                yield self.offset + index, code * unit

    def as_dict(self) -> dict:
        return {"source": self.source, "tile": self.tile, "offset": self.offset, "shift": self.shift,
                "support": self.support, "codes": list(self.data), "base": self.base}
