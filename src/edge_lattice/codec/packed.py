"""Canonical signed code packing with explicit unused tail bits."""
from fractions import Fraction
from math import ceil

from .contracts import Encoded, FORMATS


def layout(bits: int):
    if type(bits) is not int or bits not in FORMATS:
        raise ValueError(f"unsupported tile width: {bits}")
    return FORMATS[bits]


def grid(values, bits: int) -> Fraction:
    spec = layout(bits)
    peak = max(map(abs, values), default=Fraction(0))
    return Fraction(max(1, ceil(peak / spec.positive_limit)))


def pack(values, bits: int) -> Encoded:
    spec = layout(bits)
    sample = tuple(values)
    if not sample:
        raise ValueError("cannot encode an empty tile")
    unit = grid(sample, bits)
    codes = tuple(round(point / unit) for point in sample)
    if any(abs(code) > spec.positive_limit for code in codes):
        raise ValueError("tile code exceeds symmetric lattice")
    if bits == 8:
        payload = bytes(code & 255 for code in codes)
    else:
        byte_values = bytearray(spec.byte_count(len(codes)))
        for index, code in enumerate(codes):
            byte_values[index // 2] |= (code & 15) << (4 * (index % 2))
        payload = bytes(byte_values)
    return Encoded(len(sample), bits, unit, payload)


def unpack(item: Encoded) -> tuple[Fraction, ...]:
    spec = layout(item.bits)
    if item.unit <= 0 or item.length <= 0 or len(item.payload) != spec.byte_count(item.length):
        raise ValueError("invalid tile encoding")
    if item.bits == 4 and item.length % 2 and item.payload[-1] & 240:
        raise ValueError("nonzero padding nibble")
    mask = (1 << item.bits) - 1
    midpoint = 1 << (item.bits - 1)
    decoded = []
    for index in range(item.length):
        octet = item.payload[index] if item.bits == 8 else item.payload[index // 2] >> (4 * (index % 2))
        code = octet & mask
        if code >= midpoint:
            code -= mask + 1
        if code == -midpoint:
            raise ValueError("encountered reserved signed code")
        decoded.append(code * item.unit)
    return tuple(decoded)
