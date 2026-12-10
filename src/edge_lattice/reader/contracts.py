"""Device firmware contract and installed checkpoint history."""
from dataclasses import dataclass


CAPABILITIES = {"v1": frozenset((4,)), "v2": frozenset((4, 8))}


@dataclass(frozen=True)
class Device:
    key: str
    firmware: str
    history: tuple[str, ...]

    @property
    def installed(self) -> str | None:
        return self.history[-1] if self.history else None

    @property
    def bits(self) -> frozenset[int]:
        return CAPABILITIES[self.firmware]

    def as_dict(self) -> dict:
        return {"device": self.key, "firmware": self.firmware, "supported_widths": sorted(self.bits),
                "installed": self.installed, "history": list(self.history)}
