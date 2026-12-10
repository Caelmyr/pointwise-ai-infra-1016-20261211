import json
import unittest
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from edge_lattice.calibration.service import lane_report, plan_options
from edge_lattice.merge.service import coverage_gaps
from edge_lattice.publication.commission import Commission
from edge_lattice.publication.service import dispatch
from edge_lattice.reader.contracts import CAPABILITIES
from edge_lattice.reader.service import Fleet
from edge_lattice.tiles.contracts import Blueprint, Fragment, Shape
from edge_lattice.tiles.service import blueprint, fragments


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class ReleaseCase(unittest.TestCase):
    def setUp(self):
        local = TemporaryDirectory()
        self.addCleanup(local.cleanup)
        self.home = Path(local.name)
        self.commission = Commission(self.home)
        self.spec = blueprint(EXAMPLES / "blueprint.json")
        self.blocks = tuple(fragments(EXAMPLES / "fragments.jsonl"))


class TestFragmentBases(ReleaseCase):
    def test_foreign_base_rejects_even_when_values_are_identical(self):
        retry = Fragment("worker-east", "detail", 0, 0, 1, (113, 1, -7, 9), "prior")
        with self.assertRaisesRegex(ValueError, "does not match blueprint"):
            self.commission.release(self.spec, "field", [*self.blocks, retry])
        self.assertEqual(self.commission.catalog.revisions(), [])

    def test_mask_only_fragment_on_foreign_base_is_ignored(self):
        stale = Fragment("stale", "detail", 0, 0, 1, (None, None, None, None), "prior")
        issued = self.commission.release(self.spec, "field", [*self.blocks, stale])
        self.assertEqual(issued["ignored"], 1)
        self.assertEqual(issued["payload_bytes"], 6)


class TestSlicedEquivalence(ReleaseCase):
    def test_reordered_slices_reduce_to_the_same_cells(self):
        reshaped = tuple(fragments(EXAMPLES / "sliced.jsonl"))
        sliced = self.commission.report(self.spec, reshaped)
        original = self.commission.report(self.spec, self.blocks)
        self.assertEqual(sliced["reduction"]["cells"], original["reduction"]["cells"])
        self.assertEqual([cell["mean"] for cell in sliced["reduction"]["cells"]["detail"]],
                         ["113", "1", "-7", "9"])
        self.assertEqual(sliced["reduction"]["duplicates"], 1)
        self.assertEqual(sliced["reduction"]["masked"], 2)
        self.assertEqual(sliced["gaps"], [])

    def test_uncovered_cells_are_located_and_block_publication(self):
        partial = self.blocks[:2]
        report = self.commission.report(self.spec, partial)
        self.assertEqual(report["gaps"], [{"tile": "detail", "cells": 4, "coordinates": [0, 1, 2, 3],
                                           "first": 0, "last": 3}])
        with self.assertRaisesRegex(ValueError, "uncovered cells: detail at"):
            self.commission.release(self.spec, "partial", partial)
        self.assertEqual(self.commission.catalog.revisions(), [])


class TestDefaultRelease(ReleaseCase):
    def test_default_plan_keeps_fine_lane_and_fits_budget(self):
        issued = self.commission.release(self.spec, "field", self.blocks)
        self.assertEqual(issued["widths"], {"anchor": 4, "detail": 8})
        self.assertEqual(issued["payload_bytes"], 6)
        self.assertTrue(issued["fine"])
        self.assertEqual(issued["readers"], ["v2"])
        self.assertTrue(issued["lanes"]["v2"]["fine"])
        self.assertFalse(issued["lanes"]["v1"]["available"])

    def test_default_release_is_its_own_retry_and_conflict_is_explicit(self):
        first = self.commission.release(self.spec, "field", self.blocks)
        again = self.commission.release(self.spec, "field", self.blocks)
        self.assertEqual(first["published"], again["published"])
        changed = tuple(Fragment(frame.source, frame.tile, frame.offset, frame.shift, frame.support,
                                 tuple(0 if code is not None else None for code in frame.data), frame.base)
                        for frame in self.blocks)
        with self.assertRaisesRegex(ValueError, "previously published"):
            self.commission.release(self.spec, "field", changed)
        self.assertEqual(self.commission.catalog.revisions(), ["field"])

    def test_options_expose_the_same_default(self):
        payload = {"blueprint": self.spec.as_dict(), "fragments": [row.as_dict() for row in self.blocks]}
        code, report = dispatch(self.commission, "POST", "/options", payload)
        self.assertEqual(code, 200)
        self.assertEqual(report["default"]["widths"], {"anchor": 4, "detail": 8})
        self.assertEqual(report["default"]["size"], 6)
        self.assertEqual(report["default"]["readers"], ["v2"])


class TestDeviceQualification(ReleaseCase):
    def setUp(self):
        super().setUp()
        self.commission.seed(self.spec, json.loads((EXAMPLES / "seed.json").read_text()))
        self.commission.devices.register("old", "v1")
        self.commission.devices.register("new", "v2")
        self.commission.devices.activate("old", "anchor")
        self.commission.devices.activate("new", "anchor")

    def mixed(self):
        self.commission.pack(self.spec, "mixed", self.blocks, ["detail"])
        return self.commission.catalog.load("mixed")

    def test_v1_install_of_divisible_mixed_image_is_refused_and_survives_restart(self):
        image = self.mixed()
        self.assertTrue(image.certificate["ordinary"])
        with self.assertRaisesRegex(ValueError, "cannot decode widths"):
            Fleet(self.home).activate("old", "mixed")
        reopened = Fleet(self.home)
        self.assertEqual(reopened.ledger.read("old").history, ("anchor",))
        self.assertEqual(reopened.lookup("old", "detail", "ordinary")["values"], ["1", "1", "2", "2"])
        self.assertEqual(reopened.query("old")["revision"], "anchor")

    def test_v2_installs_the_same_image_and_serves_both_lanes(self):
        self.mixed()
        Fleet(self.home).activate("new", "mixed")
        reopened = Fleet(self.home)
        self.assertEqual(reopened.query("new")["revision"], "mixed")
        self.assertEqual(reopened.lookup("new", "detail", "fine")["values"], ["113", "1", "-7", "9"])
        self.assertEqual(reopened.lookup("new", "detail", "ordinary")["revision"], "mixed")

    def test_install_route_reports_refusal_without_moving_the_reader(self):
        self.mixed()
        code, error = dispatch(self.commission, "POST", "/install", {"device": "old", "revision": "mixed"})
        self.assertEqual(code, 400)
        self.assertIn("cannot decode widths", error["error"])
        self.assertEqual(Fleet(self.home).ledger.read("old").installed, "anchor")


class TestReleaseWindow(ReleaseCase):
    def setUp(self):
        super().setUp()
        self.commission.seed(self.spec, json.loads((EXAMPLES / "seed.json").read_text()))
        self.commission.devices.register("old", "v1")
        self.commission.devices.register("new", "v2")
        self.commission.devices.activate("old", "anchor")
        self.commission.devices.activate("new", "anchor")
        self.commission.release(self.spec, "field", self.blocks)

    def test_one_push_per_device_and_retry_is_idempotent(self):
        first = self.commission.deploy("rel", "field", ["old", "new"])
        self.assertEqual(first["moved"], ["new"])
        self.assertEqual([entry["device"] for entry in first["blocked"]], ["old"])
        self.assertEqual(first["paces"]["pushes"], {"new": "field"})
        again = self.commission.deploy("rel", "field", ["old", "new"])
        self.assertEqual([entry["charge"] for entry in again["devices"]], ["replay"])
        self.assertEqual(again["paces"]["pushes"], {"new": "field"})
        self.assertEqual(Fleet(self.home).ledger.read("new").history, ("anchor", "field"))
        self.assertEqual(Fleet(self.home).ledger.read("old").installed, "anchor")

    def test_window_opens_once_and_a_second_revision_is_refused(self):
        self.commission.deploy("rel", "field", ["new"])
        with self.assertRaisesRegex(ValueError, "already opened"):
            self.commission.deploy("rel", "anchor", ["new"])
        self.assertEqual(Fleet(self.home).ledger.read("new").installed, "field")
        self.assertEqual(self.commission.releases.show("rel")["pushes"], {"new": "field"})

    def test_refused_install_does_not_consume_the_quota(self):
        self.commission.deploy("rel", "field", ["old"])
        self.assertEqual(self.commission.releases.show("rel")["pushes"], {})
        self.commission.devices.activate("old", "anchor")
        self.assertEqual(Fleet(self.home).ledger.read("old").history, ("anchor",))

    def test_new_process_sees_images_installations_and_window(self):
        self.commission.deploy("rel", "field", ["old", "new"])
        reopened = Commission(self.home)
        self.assertEqual(reopened.catalog.revisions(), ["anchor", "field"])
        self.assertTrue(reopened.devices.query("new")["fine"]["available"])
        self.assertEqual(reopened.devices.lookup("old", "detail", "ordinary")["values"], ["1", "1", "2", "2"])
        self.assertEqual(reopened.releases.show()["window"], "rel")


class TestLaneReport(unittest.TestCase):
    def test_lane_report_distinguishes_unavailable_and_lane_entitlement(self):
        spec = Blueprint("base", (Shape("a", 2, Fraction(0), False), Shape("d", 2, Fraction(8), True)), 6)
        vectors = {"a": (Fraction(1), Fraction(-1)), "d": (Fraction(113), Fraction(-7))}
        plans = {tuple(sorted(row["widths"].items())): row for row in plan_options(spec, vectors)}
        compact = plans[(("a", 4), ("d", 4))]
        mixed = plans[(("a", 4), ("d", 8))]
        compact_report = lane_report(compact["certificate"], set(compact["widths"].values()), "v2", CAPABILITIES)
        self.assertEqual(compact_report["fine_tiles"], [])
        self.assertTrue(compact_report["ordinary"])
        mixed_v1 = lane_report(mixed["certificate"], set(mixed["widths"].values()), "v1", CAPABILITIES)
        mixed_v2 = lane_report(mixed["certificate"], set(mixed["widths"].values()), "v2", CAPABILITIES)
        self.assertFalse(mixed_v1["available"])
        self.assertEqual(mixed_v1["missing_widths"], [8])
        self.assertEqual(mixed_v2["fine_tiles"], ["d"])
