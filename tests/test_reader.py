import unittest
from fractions import Fraction as Q
from pathlib import Path
from tempfile import TemporaryDirectory

from edge_lattice.catalog.contracts import Bundle
from edge_lattice.codec.service import encode
from edge_lattice.reader.service import Fleet


class TestReader(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.fleet = Fleet(self.root)
        for name, bits in (("anchor", 4), ("wide", 8)):
            descriptors, payload = encode({"query": (Q(-2), Q(2), Q(4))}, {"query": bits})
            quality = {"ordinary": True, "fine_tiles": ["query"] if bits == 8 else [],
                       "tiles": {"query": {"ordinary": True, "fine": bits == 8}}}
            self.fleet.catalog.add(Bundle(name, "anchor", descriptors, quality, payload, 3))
        self.fleet.register("old", "v1")
        self.fleet.register("new", "v2")

    def test_ordinary_lookup_after_reopen(self):
        self.fleet.activate("old", "anchor")
        result = Fleet(self.root).lookup("old", "query", "ordinary")
        self.assertEqual(result["revision"], "anchor")
        self.assertEqual(result["values"], ["-2", "2", "4"])
        self.assertEqual(Fleet(self.root).shortlist("old", "ordinary")["tiles"], ["query"])

    def test_readiness_inspects_both_reader_generations(self):
        readiness = self.fleet.readiness("wide")
        status = {record["device"]: record for record in readiness["devices"]}
        self.assertTrue(status["new"]["compatible"])
        self.assertEqual(status["old"]["missing_widths"], [8])
        self.assertEqual(self.fleet.ledger.read("old").history, ())

    def test_compatible_reader_can_score_fine_lane(self):
        self.fleet.activate("new", "wide")
        result = self.fleet.score("new", "query", "fine", [1, "3/2", 2])
        self.assertEqual(result["score"], "9")
        window = self.fleet.window("new", "query", "fine", 1, 3)
        self.assertEqual(window["values"], ["2", "4"])
        self.assertEqual(window["revision"], "wide")

    def test_fine_entitlement_and_vector_width_are_checked(self):
        self.fleet.activate("new", "anchor")
        with self.assertRaisesRegex(ValueError, "not certified"):
            self.fleet.lookup("new", "query", "fine")
        with self.assertRaisesRegex(ValueError, "does not fit"):
            self.fleet.score("new", "query", "ordinary", [1])
        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.fleet.lookup("new", "absent", "ordinary")

    def test_idempotent_install_does_not_duplicate_history(self):
        first = self.fleet.activate("new", "anchor")
        self.assertEqual(self.fleet.activate("new", "anchor"), first)
        self.fleet.activate("new", "wide")
        self.assertEqual(Fleet(self.root).ledger.read("new").history, ("anchor", "wide"))
        self.assertEqual(self.fleet.utilization(), [{"firmware": "v1", "revision": None, "count": 1},
                                                   {"firmware": "v2", "revision": "wide", "count": 1}])

    def test_enrollment_identity_and_bad_install_leave_state(self):
        self.fleet.activate("old", "anchor")
        with self.assertRaisesRegex(ValueError, "another firmware"):
            self.fleet.register("old", "v2")
        with self.assertRaises(FileNotFoundError):
            self.fleet.activate("old", "absent")
        with self.assertRaisesRegex(ValueError, "bad device"):
            self.fleet.register("../outside", "v1")
        self.assertEqual(self.fleet.ledger.read("old").history, ("anchor",))

    def test_diagnostics_does_not_switch_recovered_readers(self):
        self.fleet.activate("old", "anchor")
        self.fleet.activate("new", "wide")
        devices = {item["device"]: item for item in Fleet(self.root).diagnose()}
        self.assertEqual(devices["new"]["archive"], [{"revision": "wide", "available": True, "unsupported": []}])
        self.assertEqual(devices["old"]["installed"], "anchor")
        self.assertEqual(devices["old"]["archive"], [{"revision": "anchor", "available": True, "unsupported": []}])
        (self.root / "images/wide.elat").unlink()
        old, new = sorted(Fleet(self.root).diagnose(), key=lambda item: item["device"], reverse=True)
        self.assertTrue(old["archive"][0]["available"])
        self.assertFalse(new["archive"][0]["available"])
        self.assertEqual(new["installed"], "wide")
