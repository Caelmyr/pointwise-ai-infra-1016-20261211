"""The preparation record links reduction to the specific immutable image."""
from dataclasses import dataclass

from ..catalog.contracts import Bundle
from ..merge.contracts import Reduction


@dataclass(frozen=True)
class Prepared:
    artifact: Bundle
    numeric: Reduction | None
    plan: dict[str, int]

    def as_dict(self) -> dict:
        return {"image": self.artifact.metadata(), "widths": self.plan,
                "support": None if self.numeric is None else self.numeric.sources}


GET_ROUTES = ("/healthz", "/routes", "/images", "/fleet", "/diagnose")
POST_ROUTES = ("/report", "/pack", "/register", "/install", "/lookup", "/score", "/options", "/replay", "/readiness", "/audit", "/quality", "/shortlist", "/window", "/verify")
