"""Encode a tile dictionary and read individual tiles by byte range."""
from fractions import Fraction

from ..tiles.service import name
from .contracts import Encoded
from .packed import layout, pack, unpack


def encode(vectors: dict, target: dict[str, int]) -> tuple[dict, bytes]:
    if vectors.keys() != target.keys():
        raise ValueError("width plan must cover every tile")
    descriptors = {}
    chunks = bytearray()
    for key in sorted(vectors):
        name(key, "tile key")
        parsed = pack(vectors[key], target[key])
        descriptors[key] = parsed.meta(len(chunks))
        chunks.extend(parsed.payload)
    return descriptors, bytes(chunks)


def descriptor(meta, payload_size: int) -> tuple[int, int, int, int, Fraction]:
    if not isinstance(meta, dict):
        raise ValueError("tile descriptor must be an object")
    cells, bits, start, size = (meta.get(key) for key in ("cells", "bits", "offset", "size"))
    if any(type(x) is not int for x in (cells, bits, start, size)):
        raise ValueError("invalid tile offset, size or width")
    lo = layout(bits)
    try:
        unit = Fraction(meta.get("unit"))
    except (TypeError, ValueError, ZeroDivisionError) as exc:
        raise ValueError("invalid tile unit") from exc
    if cells <= 0 or size != lo.byte_count(cells) or not 0 <= start <= payload_size - size or unit <= 0:
        raise ValueError("tile descriptor falls outside its payload")
    return cells, bits, start, size, unit


def decode_tile(meta, payload: bytes) -> tuple:
    cells, bits, start, size, unit = descriptor(meta, len(payload))
    return unpack(Encoded(cells, bits, unit, payload[start:start + size]))


def validate_offsets(descriptors: dict, payload_size: int) -> None:
    position = 0
    for key, tile in sorted(descriptors.items()):
        name(key, "tile key")
        _, _, offset, size, _ = descriptor(tile, payload_size)
        if position != offset:
            raise ValueError(f"gap or overlap at tile {key}")
        position += size
    if position != payload_size:
        raise ValueError("unindexed bytes in tile payload")


def read_window(meta, payload: bytes, first: int, stop: int) -> tuple:
    cells, bits, start, _, unit = descriptor(meta, len(payload))
    if type(first) is not int or type(stop) is not int or not 0 <= first <= stop <= cells:
        raise ValueError("requested range outside tile")
    if first == stop:
        return ()
    if bits == 8:
        width = stop - first
        octets = payload[start + first:start + stop]
        return unpack(Encoded(width, bits, unit, octets))
    low, high = first // 2, (stop + 1) // 2
    octets = payload[start + low:start + high]
    actual_cells = min(cells, high * 2) - low * 2
    decoded = unpack(Encoded(actual_cells, bits, unit, octets))
    return decoded[first % 2:first % 2 + stop - first]


def digest_table(descriptors: dict, payload: bytes) -> list[dict]:
    from hashlib import sha256

    validate_offsets(descriptors, len(payload))
    table = []
    for tile, meta in sorted(descriptors.items()):
        cells, bits, offset, size, unit = descriptor(meta, len(payload))
        decode_tile(meta, payload)
        table.append({"tile": tile, "cells": cells, "bits": bits, "offset": offset, "size": size,
                      "scale": str(unit), "sha256": sha256(payload[offset:offset + size]).hexdigest()})
    return table


def sizes(widths: dict, vectors: dict) -> dict:
    if widths.keys() != vectors.keys():
        raise ValueError("size report requires complete width coverage")
    by_tile = {key: layout(widths[key]).byte_count(len(vector)) for key, vector in vectors.items()}
    return {"total": sum(by_tile.values()), "bytes_by_tile": by_tile}


def payload_shape(descriptors: dict, payload: bytes) -> dict:
    validate_offsets(descriptors, len(payload))
    by_width = {}
    for tile in descriptors.values():
        count = by_width.setdefault(str(tile["bits"]), {"tiles": 0, "cells": 0, "bytes": 0})
        count["tiles"] += 1
        count["cells"] += tile["cells"]
        count["bytes"] += tile["size"]
    return {"total_cells": sum(cell["cells"] for cell in by_width.values()), "widths": by_width}
