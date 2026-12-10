"""Immutable edge release and device-facing metadata."""
from dataclasses import dataclass


MAGIC = b"ELAT\x01"
MAX_HEADER = 4 * 1024 * 1024


@dataclass(frozen=True)
class Bundle:
    revision: str
    source: str
    descriptors: dict
    certificate: dict
    payload: bytes
    limit: int

    def metadata(self) -> dict:
        return {"revision": self.revision, "source": self.source, "tiles": self.descriptors,
                "certificate": self.certificate, "limit": self.limit, "payload_bytes": len(self.payload)}

    @property
    def required_widths(self) -> tuple[int, ...]:
        return tuple(sorted({row["bits"] for row in self.descriptors.values()}))


class BundleConflict(ValueError):
    """A revision name has already been bound to different bytes."""
