import unittest
from fractions import Fraction as Q

from edge_lattice.codec.contracts import Encoded
from edge_lattice.codec.packed import grid, pack, unpack
from edge_lattice.codec.service import decode_tile, digest_table, encode, read_window, sizes, validate_offsets


class TestCodec(unittest.TestCase):
    def test_nibble_payload_is_signed_and_little_nibble_first(self):
        values = (Q(7), Q(-7), Q(-1), Q(0), Q(3))
        encoded = pack(values, 4)
        self.assertEqual(encoded.payload, b"\x97\x0f\x03")
        self.assertEqual(encoded.unit, 1)
        self.assertEqual(unpack(encoded), values)

    def test_zero_tile_uses_positive_unit(self):
        empty_signal = (Q(0),) * 7
        for bits in (4, 8):
            with self.subTest(bits=bits):
                self.assertEqual(grid(empty_signal, bits), 1)
                stored = pack(empty_signal, bits)
                self.assertEqual(unpack(stored), empty_signal)
                self.assertEqual(set(stored.payload), {0})

    def test_mixed_width_tail_and_exact_grid(self):
        source = {"a": (Q(6), Q(3), Q(0)), "detail": tuple(map(Q, (113, 1, -7, 9)))}
        mapping = {"detail": 8, "a": 4}
        meta, blob = encode(source, mapping)
        self.assertEqual(len(blob), 6)
        self.assertEqual(meta["detail"]["offset"], 2)
        self.assertEqual(sizes(mapping, source), {"total": 6, "bytes_by_tile": {"a": 2, "detail": 4}})
        self.assertEqual(decode_tile(meta["detail"], blob), source["detail"])
        self.assertEqual(decode_tile(meta["a"], blob), source["a"])

    def test_coarse_rounding_errors_are_concrete(self):
        values = tuple(map(Q, (113, 1, -7, 9)))
        assigned = pack(values, 4)
        self.assertEqual(assigned.unit, 17)
        self.assertEqual(unpack(assigned), (119, 0, 0, 17))
        tie = pack((Q(13), Q(1), Q(3), Q(-3)), 4)
        self.assertEqual(tie.unit, 2)
        self.assertEqual(unpack(tie), (12, 0, 4, -4))

    def test_reserved_code_and_tail_garbage_fail(self):
        for malformed in (Encoded(1, 4, Q(1), b"\x08"), Encoded(1, 4, Q(1), b"\x11"),
                          Encoded(1, 8, Q(1), b"\x80"), Encoded(2, 8, Q(1), b"")):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                unpack(malformed)

    def test_window_queries_agree_with_full_decode(self):
        values = tuple(map(Q, (-1, 2, 3, 4, -1)))
        for bits in (4, 8):
            meta, data = encode({"tile": values}, {"tile": bits})
            for first in range(len(values)):
                for stop in range(first, len(values) + 1):
                    self.assertEqual(read_window(meta["tile"], data, first, stop), values[first:stop])
            with self.assertRaisesRegex(ValueError, "outside tile"):
                read_window(meta["tile"], data, 0, 6)

    def test_validated_byte_ranges_cover_payload_once(self):
        meta, blob = encode({"a": (Q(1),), "b": (Q(2),)}, {"a": 4, "b": 8})
        digest = digest_table(meta, blob)
        self.assertEqual([entry["offset"] for entry in digest], [0, 1])
        self.assertNotEqual(digest[0]["sha256"], digest[1]["sha256"])
        meta["b"]["offset"] = 0
        with self.assertRaisesRegex(ValueError, "gap or overlap"):
            validate_offsets(meta, len(blob))

    def test_descriptor_rejects_boolean_dimensions_and_overshoot(self):
        meta, blob = encode({"a": (Q(1), Q(2))}, {"a": 4})
        row = meta["a"]
        for change in ({"cells": True}, {"bits": False}, {"offset": -1}, {"size": 2}, {"unit": "0"},
                       {"offset": 1}, {"unit": "pending"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                decode_tile({**row, **change}, blob)
        self.assertEqual(read_window(row, blob, 2, 2), ())
