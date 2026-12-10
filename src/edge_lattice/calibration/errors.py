"""Compute exact losses on the decoded image, including disappearing signs."""
from fractions import Fraction

from ..codec.service import decode_tile
from ..tiles.contracts import Blueprint, Shape
from .contracts import Certificate, TileError


def sign(value):
    return (value > 0) - (value < 0)


def tile_error(shape: Shape, raw: tuple, decoded: tuple) -> TileError:
    if len(raw) != shape.length or len(decoded) != shape.length:
        raise ValueError(f"candidate changed tile shape: {shape.key}")
    total = largest = Fraction(0)
    changed = []
    for axis, (expected, actual) in enumerate(zip(raw, decoded)):
        error = abs(expected - actual)
        largest = max(largest, error)
        total += error
        if sign(expected) != sign(actual):
            changed.append(axis)
    return TileError(shape.length, largest, total, tuple(changed), largest <= shape.tolerance,
                     shape.fine and largest == 0)


def certify(blueprint: Blueprint, vectors: dict, descriptors: dict, payload: bytes) -> Certificate:
    expected = {shape.key for shape in blueprint.shapes}
    if vectors.keys() != expected or descriptors.keys() != expected:
        raise ValueError("certificate requires complete registered tile inventory")
    by_tile = {}
    for shape in blueprint.shapes:
        by_tile[shape.key] = tile_error(shape, vectors[shape.key], decode_tile(descriptors[shape.key], payload))
    return Certificate(by_tile)
