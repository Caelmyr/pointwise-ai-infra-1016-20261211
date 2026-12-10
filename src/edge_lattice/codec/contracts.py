"""Binary tile layout and storage descriptor."""
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class TileFormat:
    bits: int
    positive_limit: int

    def byte_count(self, cells):
        return (self.bits * cells + 7) // 8


NIBBLE = TileFormat(4, 7)
BYTE = TileFormat(8, 127)
FORMATS = {item.bits: item for item in (NIBBLE, BYTE)}


@dataclass(frozen=True)
class Encoded:
    length: int
    bits: int
    unit: Fraction
    payload: bytes

    def meta(self, start: int) -> dict:
        return {"cells": self.length, "bits": self.bits, "unit": str(self.unit),
                "offset": start, "size": len(self.payload)}
