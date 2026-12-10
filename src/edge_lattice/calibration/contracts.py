"""Quantization certificates for the coarse and high-resolution query lanes."""
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class TileError:
    size: int
    largest: Fraction
    total: Fraction
    flipped: tuple[int, ...]
    coarse: bool
    fine: bool

    def as_dict(self) -> dict:
        return {"size": self.size, "max_abs": str(self.largest), "mean_abs": str(self.total / self.size),
                "changed_sign": list(self.flipped), "ordinary": self.coarse, "fine": self.fine}


@dataclass(frozen=True)
class Certificate:
    tiles: dict[str, TileError]

    @property
    def ordinary(self):
        return all(report.coarse for report in self.tiles.values())

    def as_dict(self):
        return {"ordinary": self.ordinary, "fine_tiles": sorted(name for name, r in self.tiles.items() if r.fine),
                "tiles": {name: report.as_dict() for name, report in self.tiles.items()}}
