"""Estimate feasible release plans and checked per-axis losses."""
from ..codec.service import encode
from ..tiles.contracts import Blueprint
from .contracts import Certificate
from .errors import certify, tile_error


def require_ordinary(certificate: Certificate) -> None:
    breached = sorted(name for name, result in certificate.tiles.items() if not result.coarse)
    if breached:
        raise ValueError(f"ordinary error limit exceeded for {', '.join(breached)}")


def plan_options(spec: Blueprint, vectors: dict) -> list[dict]:
    compact = {shape.key: 4 for shape in spec.shapes}
    widths = [compact, {shape.key: 8 if shape.fine else 4 for shape in spec.shapes},
              {shape.key: 8 for shape in spec.shapes}]
    seen = set()
    options = []
    for encoding in widths:
        signature = tuple(sorted(encoding.items()))
        if signature in seen:
            continue
        seen.add(signature)
        meta, data = encode(vectors, encoding)
        certificate = certify(spec, vectors, meta, data)
        options.append({"widths": encoding, "size": len(data), "fits": len(data) <= spec.payload_budget,
                        "certificate": certificate.as_dict()})
    return options


def choose_release(spec: Blueprint, vectors: dict, capacities: dict[str, frozenset[int]]) -> dict:
    """Default release policy: quality first, then reach, then bytes.

    Among encodings that fit the payload budget, prefer one that certifies the
    ``fine`` lane, then one that opens on more enrolled readers, then the
    smaller image.  Widths are never left to the operator.  A reader that cannot
    decode the chosen image is deliberately left on its previous revision rather
    than forcing a downgraded release for the whole fleet; its ordinary lane
    keeps working on that older image.  If nothing fits the budget the error
    names the shortfall instead of publishing a degraded artifact.
    """
    options = plan_options(spec, vectors)
    scored = []
    for option in options:
        required = set(option["widths"].values())
        certificate = option["certificate"]
        scored.append({
            "widths": option["widths"],
            "size": option["size"],
            "fits": option["fits"],
            "fine": bool(certificate["fine_tiles"]),
            "readers": [reader for reader, known in capacities.items() if required <= known],
        })
    in_budget = [row for row in scored if row["fits"]]
    if not in_budget:
        raise ValueError(f"no encoding fits payload budget of {spec.payload_budget} bytes: "
                         f"smallest needs {min(row['size'] for row in scored)} bytes")
    chosen = max(in_budget, key=lambda row: (row["fine"], len(row["readers"]), row["size"]))
    return {"chosen": chosen, "candidates": scored}


def contrast(spec: Blueprint, observed: dict, baseline: dict) -> list[dict]:
    differences = []
    for shape in spec.shapes:
        first = baseline[shape.key]
        second = observed[shape.key]
        if first == second:
            continue
        result = tile_error(shape, first, second)
        differences.append({"tile": shape.key, **result.as_dict()})
    return differences


def eligible_tiles(certificate: Certificate, lane: str) -> list[str]:
    if lane not in ("ordinary", "fine"):
        raise ValueError("unknown query lane")
    result = []
    for key, evidence in certificate.tiles.items():
        allowed = evidence.coarse if lane == "ordinary" else evidence.fine
        if allowed:
            result.append(key)
    return sorted(result)


def lane_report(certificate: dict, required_bits: set[int], firmware: str, capacities: dict) -> dict:
    """What each query lane can do on a reader that opened this image."""
    bits = capacities.get(firmware)
    if bits is None:
        raise ValueError(f"unknown firmware: {firmware}")
    missing = sorted(set(required_bits) - set(bits), reverse=True)
    if missing:
        return {"firmware": firmware, "available": False, "missing_widths": missing,
                "ordinary": False, "fine": False, "ordinary_tiles": [], "fine_tiles": []}
    ordinary = sorted(key for key, row in certificate["tiles"].items() if row["ordinary"])
    fine = sorted(key for key, row in certificate["tiles"].items() if row["fine"])
    return {"firmware": firmware, "available": True, "missing_widths": [],
            "ordinary": certificate["ordinary"], "fine": bool(fine),
            "ordinary_tiles": ordinary, "fine_tiles": fine}


def dot_error_bound(certificate: Certificate, tile: str, features: list):
    from fractions import Fraction

    from ..tiles.service import number

    if tile not in certificate.tiles:
        raise ValueError("tile not in error certificate")
    quality = certificate.tiles[tile]
    if not isinstance(features, list) or len(features) != quality.size:
        raise ValueError("query shape does not fit certificate")
    absolute_mass = sum((abs(number(value, "feature")) for value in features), Fraction(0))
    return quality.largest * absolute_mass


def risk_summary(certificate: Certificate) -> dict:
    ordinary, fine, changed = [], [], []
    total_cells = 0
    worst = None
    for tile, quality in sorted(certificate.tiles.items()):
        total_cells += quality.size
        if quality.coarse:
            ordinary.append(tile)
        if quality.fine:
            fine.append(tile)
        if quality.flipped:
            changed.append({"tile": tile, "coordinates": list(quality.flipped)})
        if worst is None or quality.largest > worst[0]:
            worst = quality.largest, tile
    peak = None if worst is None else {"tile": worst[1], "error": str(worst[0])}
    return {"cells": total_cells, "ordinary_tiles": ordinary, "fine_tiles": fine,
            "worst_tile": peak, "sign_changes": changed}


def capability_matrix(options: list[dict], capacities: dict[str, set[int]]) -> list[dict]:
    matrix = []
    for option in options:
        required = set(option["widths"].values())
        admitted = sorted(reader for reader, known in capacities.items() if required <= known)
        matrix.append({"payload": option["size"], "fits": option["fits"], "compatible": admitted,
                       "ordinary": option["certificate"]["ordinary"],
                       "fine_tiles": option["certificate"]["fine_tiles"]})
    return matrix


def geometry_report(evidence: Certificate, sizes: dict) -> list[dict]:
    rows = []
    for key, quality in sorted(evidence.tiles.items()):
        size = sizes[key]
        rows.append({"tile": key, "cells": quality.size, "bytes": size,
                     "max_abs": str(quality.largest), "error_per_byte": str(quality.total / size),
                     "fine": quality.fine, "zero_error": quality.largest == 0})
    return rows


def verify_certificate_layout(certificate: dict, descriptors: dict) -> None:
    if not isinstance(certificate, dict) or type(certificate.get("ordinary")) is not bool:
        raise ValueError("malformed quality certificate")
    by_tile = certificate.get("tiles")
    if not isinstance(by_tile, dict) or by_tile.keys() != descriptors.keys():
        raise ValueError("quality certificate does not cover the image")
    fine = []
    ordinary = True
    for key, result in by_tile.items():
        if not isinstance(result, dict) or any(type(result.get(lane)) is not bool for lane in ("ordinary", "fine")):
            raise ValueError(f"invalid lookup eligibility for tile {key}")
        if result["fine"]:
            if not result["ordinary"]:
                raise ValueError(f"fine eligibility requires ordinary certification: {key}")
            fine.append(key)
        ordinary = ordinary and result["ordinary"]
    if certificate.get("fine_tiles") != sorted(fine) or certificate["ordinary"] != ordinary:
        raise ValueError("certificate summary and tile eligibility differ")
