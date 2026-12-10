"""Operator-side inspection and publication of a staged edge image."""
from pathlib import Path

from ..calibration.service import capability_matrix, certify, contrast, dot_error_bound, geometry_report, plan_options, require_ordinary, risk_summary
from ..catalog.contracts import Bundle
from ..catalog.service import Catalog
from ..codec.service import decode_tile, encode, sizes
from ..merge.service import exact_mass_balance, reduce, replay_cuts, source_disagreement, support_map, tightest_support
from ..reader.contracts import CAPABILITIES
from ..reader.service import Fleet
from ..tiles.contracts import Blueprint
from ..tiles.service import check_seed, name, revision_layout, source_inventory
from .contracts import Prepared


class Commission:
    def __init__(self, root: Path):
        self.catalog = Catalog(root)
        self.devices = Fleet(root)

    def report(self, spec: Blueprint, fragments) -> dict:
        records = tuple(fragments)
        numeric = reduce(spec, records)
        return {"reduction": numeric.as_dict(), "support": support_map(numeric),
                "source_layout": source_inventory(records), "bases": revision_layout(records),
                "weakest_cells": tightest_support(numeric), "polarity": exact_mass_balance(numeric), "disagreement": source_disagreement(spec, records)}

    def options(self, spec: Blueprint, fragments) -> dict:
        numeric = reduce(spec, fragments)
        possible = plan_options(spec, numeric.to_vectors())
        return {"revision": spec.revision, "payload_budget": spec.payload_budget,
                "options": possible, "readers": capability_matrix(possible, CAPABILITIES)}

    def prepare(self, spec: Blueprint, revision: str, fragments, wide: list[str]) -> Prepared:
        numeric = reduce(spec, fragments)
        prepared = self._pack(spec, revision, numeric.to_vectors(), wide)
        return Prepared(prepared.artifact, numeric, prepared.plan)

    def _pack(self, spec: Blueprint, revision: str, vectors: dict, wide: list[str]) -> Prepared:
        name(revision, "target revision")
        if len(wide) != len(set(wide)) or not set(wide) <= vectors.keys():
            raise ValueError("wide tiles must be unique registered tile keys")
        take_wide = set(wide)
        widths = {key: 8 if key in take_wide else 4 for key in vectors}
        meta, data = encode(vectors, widths)
        if len(data) > spec.payload_budget:
            raise ValueError(f"payload requires {len(data)} bytes, budget is {spec.payload_budget}")
        quality = certify(spec, vectors, meta, data)
        require_ordinary(quality)
        return Prepared(Bundle(revision, spec.revision, meta, quality.as_dict(), data, spec.payload_budget), None, widths)

    def seed(self, spec: Blueprint, seed) -> dict:
        prepared = self._pack(spec, spec.revision, check_seed(spec, seed), [])
        return self.catalog.add(prepared.artifact)

    def pack(self, spec: Blueprint, revision: str, fragments, wide: list[str]) -> dict:
        prepared = self.prepare(spec, revision, fragments, wide)
        return {**prepared.as_dict(), "published": self.catalog.add(prepared.artifact)}

    def difference(self, spec: Blueprint, before: str, after: str) -> dict:
        images = [self.catalog.load(revision) for revision in (before, after)]
        values = [{key: decode_tile(meta, artifact.payload) for key, meta in artifact.descriptors.items()}
                  for artifact in images]
        return {"from": before, "to": after, "by_tile": contrast(spec, values[1], values[0])}

    def replay(self, spec: Blueprint, fragments, widths) -> dict:
        if not isinstance(widths, list) or not 1 <= len(widths) <= 16:
            raise ValueError("provide up to sixteen alternative widths")
        return replay_cuts(spec, tuple(fragments), widths)

    def quality(self, spec: Blueprint, fragments, revision: str, query) -> dict:
        image = self.catalog.load(revision)
        reduced = reduce(spec, fragments)
        evidence = certify(spec, reduced.to_vectors(), image.descriptors, image.payload)
        report = risk_summary(evidence)
        storage = sizes({key: row["bits"] for key, row in image.descriptors.items()}, reduced.to_vectors())
        report["geometry"] = geometry_report(evidence, storage["bytes_by_tile"])
        report["revision"] = revision
        report["matches_issued"] = evidence.as_dict() == image.certificate
        if query is not None:
            if not isinstance(query, dict):
                raise ValueError("query check must be an object")
            report["score_error_bound"] = str(dot_error_bound(evidence, query["tile"], query["features"]))
        return report
