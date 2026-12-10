"""Operator-side inspection and publication of a staged edge image."""
from pathlib import Path

from ..calibration.service import (capability_matrix, certify, choose_release, contrast, dot_error_bound,
                                   geometry_report, lane_report, plan_options, require_ordinary, risk_summary)
from ..catalog.contracts import Bundle
from ..catalog.service import Catalog
from ..codec.service import decode_tile, encode, sizes
from ..merge.service import (coverage_gaps, exact_mass_balance, reduce, replay_cuts, source_disagreement,
                             support_map, tightest_support)
from ..reader.contracts import CAPABILITIES
from ..reader.service import Fleet
from ..reader.window import WindowConflict, Windows
from ..tiles.contracts import Blueprint
from ..tiles.service import check_seed, name, revision_layout, source_inventory
from .contracts import Prepared


class Commission:
    def __init__(self, root: Path):
        self.root = root
        self.catalog = Catalog(root)
        self.devices = Fleet(root)
        self.releases = Windows(root)

    def report(self, spec: Blueprint, fragments) -> dict:
        records = tuple(fragments)
        numeric = reduce(spec, records)
        return {"reduction": numeric.as_dict(), "support": support_map(numeric),
                "gaps": coverage_gaps(numeric),
                "source_layout": source_inventory(records), "bases": revision_layout(records),
                "weakest_cells": tightest_support(numeric), "polarity": exact_mass_balance(numeric), "disagreement": source_disagreement(spec, records)}

    def options(self, spec: Blueprint, fragments) -> dict:
        numeric = reduce(spec, fragments)
        possible = plan_options(spec, numeric.to_vectors())
        default = choose_release(spec, numeric.to_vectors(), CAPABILITIES)
        return {"revision": spec.revision, "payload_budget": spec.payload_budget,
                "options": possible, "readers": capability_matrix(possible, CAPABILITIES),
                "default": {"widths": default["chosen"]["widths"], "size": default["chosen"]["size"],
                            "fine": default["chosen"]["fine"], "readers": default["chosen"]["readers"]}}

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

    def _vectors(self, spec: Blueprint, fragments) -> tuple:
        numeric = reduce(spec, fragments)
        if gaps := coverage_gaps(numeric):
            detail = ", ".join(f"{gap['tile']} at {gap['coordinates']}" for gap in gaps)
            raise ValueError(f"fragments leave uncovered cells: {detail}")
        vectors = numeric.to_vectors()
        return numeric, vectors

    def seed(self, spec: Blueprint, seed) -> dict:
        prepared = self._pack(spec, spec.revision, check_seed(spec, seed), [])
        return self.catalog.add(prepared.artifact)

    def pack(self, spec: Blueprint, revision: str, fragments, wide: list[str]) -> dict:
        prepared = self.prepare(spec, revision, fragments, wide)
        return {**prepared.as_dict(), "published": self.catalog.add(prepared.artifact)}

    def release(self, spec: Blueprint, revision: str, fragments) -> dict:
        """Publish the default (richest in-budget, broadly readable) plan.

        The operator does not pick widths.  The chosen plan comes from the same
        quality/capability policy surfaced by ``options``.  Publication is
        refused unless every cell has support and ordinary tolerance holds.
        """
        numeric, vectors = self._vectors(spec, fragments)
        plan = choose_release(spec, vectors, CAPABILITIES)["chosen"]
        prepared = self._pack(spec, revision, vectors, [key for key, bits in plan["widths"].items() if bits == 8])
        if prepared.plan != plan["widths"]:
            raise ValueError("release plan changed between selection and encoding")
        published = self.catalog.add(prepared.artifact)
        lanes = {firmware: lane_report(prepared.artifact.certificate, set(prepared.artifact.required_widths),
                                       firmware, CAPABILITIES)
                 for firmware in CAPABILITIES}
        holders = self._device_views(prepared.artifact)
        return {"revision": revision, "widths": plan["widths"], "payload_bytes": plan["size"],
                "budget": spec.payload_budget, "fine": plan["fine"], "readers": plan["readers"],
                "lanes": lanes, "devices": holders, "duplicates": numeric.duplicates,
                "masked": numeric.masked, "ignored": numeric.ignored, "sources": numeric.sources,
                "published": published}

    def _device_views(self, image: Bundle) -> dict:
        """Per-generation answers for the freshly published image."""
        results = {}
        for device in self.devices.ledger.fleet():
            missing = sorted(set(image.required_widths) - device.bits, reverse=True)
            results[device.key] = {
                "firmware": device.firmware, "installed": device.installed,
                "can_move": not missing, "missing_widths": missing,
                "keeps": None if not missing else device.installed,
            }
        return results

    def deploy(self, window: str, revision: str, devices: list[str]) -> dict:
        """Push one full image to every named device inside a release window.

        Each device gets at most one complete image per window.  An identical
        retry is a no-op; a different revision is refused without consuming the
        device's allowance.  Ineligible devices are refused before the ledger is
        touched, so their installed revision stays readable.
        """
        if not isinstance(devices, list) or not devices or len(devices) != len(set(devices)):
            raise ValueError("deployment requires distinct device keys")
        image = self.catalog.load(revision)
        self.releases.open(window, revision)
        outcomes, moved, blocked = [], [], []
        for key in devices:
            try:
                charge = self.releases.charge(window, key, revision)
            except WindowConflict as exc:
                blocked.append({"device": key, "revision": revision, "error": str(exc)})
                continue
            try:
                status = self.devices.activate(key, revision)
            except (ValueError, OSError) as exc:
                self.releases.refund(window, key, revision)
                blocked.append({"device": key, "revision": revision, "error": str(exc)})
                continue
            moved.append(key)
            outcomes.append({"device": key, "revision": revision, "charge": charge, "installed": status["installed"]})
        lanes = {firmware: lane_report(image.certificate, set(image.required_widths), firmware, CAPABILITIES)
                 for firmware in CAPABILITIES}
        return {"window": window, "revision": revision, "payload_bytes": len(image.payload),
                "fits": len(image.payload) <= image.limit, "widths": list(image.required_widths),
                "devices": outcomes, "moved": moved, "blocked": blocked,
                "paces": self.releases.show(window), "lanes": lanes}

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
