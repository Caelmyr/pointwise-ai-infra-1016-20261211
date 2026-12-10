import hashlib
import unittest
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from edge_lattice.catalog.contracts import Bundle, BundleConflict
from edge_lattice.catalog.image import deserialize, serialize
from edge_lattice.catalog.service import Catalog
from edge_lattice.codec.service import encode


class TestCatalog(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.catalog = Catalog(self.root)

    def bundle(self, revision="field", bits=4, value=3):
        meta, payload = encode({"a": (Fraction(-1), Fraction(value))}, {"a": bits})
        quality = {"ordinary": True, "fine_tiles": [], "tiles": {"a": {"ordinary": True, "fine": False}}}
        return Bundle(revision, "root", meta, quality, payload, 2)

    def test_binary_archive_validates_and_restarts(self):
        image = self.bundle()
        receipt = self.catalog.add(image)
        self.assertEqual(Catalog(self.root).load(receipt["revision"]), image)
        self.assertEqual(receipt["sha256"], hashlib.sha256(serialize(image)).hexdigest())
        self.assertEqual(self.catalog.audit(image.revision)["tables"][0]["offset"], 0)
        self.assertEqual(self.catalog.revisions(), ["field"])
        self.assertEqual(self.catalog.index()[0]["required_bits"], [4])

    def test_repeated_identical_image_is_immutable(self):
        one = self.catalog.add(self.bundle())
        again = self.catalog.add(self.bundle())
        self.assertEqual(one, again)
        with self.assertRaisesRegex(BundleConflict, "previously published"):
            self.catalog.add(self.bundle(value=2))
        self.assertEqual(self.catalog.verify_against("field", one["sha256"])["payload_bytes"], 1)
        with self.assertRaisesRegex(ValueError, "differs"):
            self.catalog.verify_against("field", "expired")

    def test_archive_detects_byte_flip_and_truncation(self):
        encoded = bytearray(serialize(self.bundle()))
        self.assertEqual(deserialize(encoded).revision, "field")
        encoded[-33] ^= 1
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            deserialize(encoded)
        with self.assertRaisesRegex(ValueError, "unrecognized"):
            deserialize(encoded[:8])

    def test_archive_envelope_matches_payload_limit(self):
        image = self.bundle(bits=8)
        broken = Bundle(image.revision, image.source, image.descriptors, image.certificate, image.payload, 1)
        with self.assertRaisesRegex(ValueError, "violates"):
            self.catalog.add(broken)
        self.assertEqual(self.catalog.revisions(), [])

    def test_immutable_file_cannot_be_read_under_another_revision(self):
        self.catalog.add(self.bundle())
        image = self.root / "images/field.elat"
        forged = self.root / "images/other.elat"
        forged.write_bytes(image.read_bytes())
        with self.assertRaisesRegex(ValueError, "does not match filename"):
            self.catalog.load("other")

    def test_transfer_reuses_exact_image(self):
        source = self.catalog.add(self.bundle())
        transfer = self.root / "handoff.elat"
        result = self.catalog.export_file("field", transfer)
        self.assertEqual(result["sha256"], source["sha256"])
        with self.assertRaises(BundleConflict):
            self.catalog.export_file("field", transfer)
        fresh = Catalog(self.root / "receiver")
        self.assertEqual(fresh.import_file(transfer), source)
        self.assertEqual(fresh.load("field"), self.bundle())

    def test_contradictory_eligibility_is_denied_before_storage(self):
        artifact = self.bundle()
        quality = {"ordinary": True, "fine_tiles": ["a"],
                   "tiles": {"a": {"ordinary": True, "fine": False}}}
        amended = Bundle(artifact.revision, artifact.source, artifact.descriptors,
                         quality, artifact.payload, artifact.limit)
        with self.assertRaisesRegex(ValueError, "summary and tile eligibility differ"):
            self.catalog.add(amended)
        self.assertEqual(self.catalog.revisions(), [])

    def test_audit_layout_exposes_each_width_cost(self):
        meta, data = encode({"left": (Fraction(1),), "right": (Fraction(-1), Fraction(3))},
                            {"left": 4, "right": 8})
        quality = {"ordinary": True, "fine_tiles": [], "tiles": {
            "left": {"ordinary": True, "fine": False}, "right": {"ordinary": True, "fine": False}}}
        self.catalog.add(Bundle("wide", "root", meta, quality, data, 3))
        report = self.catalog.audit("wide")
        self.assertEqual(report["layout"], {"total_cells": 3, "widths": {"4": {"tiles": 1, "cells": 1, "bytes": 1},
                                                                  "8": {"tiles": 1, "cells": 2, "bytes": 2}}})
        self.assertEqual([row["offset"] for row in report["tables"]], [0, 1])
