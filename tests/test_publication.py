import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from edge_lattice.publication.commission import Commission
from edge_lattice.publication.service import dispatch
from edge_lattice.tiles.service import blueprint, fragments
from edge_lattice.workload import bench, fuzz


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class TestPublication(unittest.TestCase):
    def setUp(self):
        local = TemporaryDirectory()
        self.addCleanup(local.cleanup)
        self.home = Path(local.name)
        self.commission = Commission(self.home)
        self.spec = blueprint(EXAMPLES / "blueprint.json")
        self.blocks = tuple(fragments(EXAMPLES / "fragments.jsonl"))

    def fixture(self):
        return {"blueprint": self.spec.as_dict(), "fragments": [frame.as_dict() for frame in self.blocks]}

    def test_end_to_end_service_reports_real_device_value(self):
        payload = {**self.fixture(), "revision": "amber"}
        status, created = dispatch(self.commission, "POST", "/pack", payload)
        self.assertEqual(status, 201)
        self.assertEqual(created["image"]["payload_bytes"], 4)
        readback = Commission(self.home)
        self.assertEqual(dispatch(readback, "POST", "/register", {"device": "store", "firmware": "v1"})[0], 201)
        self.assertEqual(dispatch(readback, "POST", "/install", {"device": "store", "revision": "amber"})[0], 200)
        response = dispatch(readback, "POST", "/lookup", {"device": "store", "tile": "detail"})
        self.assertEqual(response[1]["values"], ["119", "0", "0", "17"])
        self.assertEqual(response[1]["revision"], "amber")

    def test_revised_artifact_can_be_compared_and_verified(self):
        seed_data = json.loads((EXAMPLES / "seed.json").read_text())
        self.commission.seed(self.spec, seed_data)
        issued = self.commission.pack(self.spec, "wide", self.blocks, ["detail"])
        comparison = self.commission.difference(self.spec, "anchor", "wide")
        self.assertTrue(comparison["by_tile"])
        document = {"revision": "wide", "sha256": issued["published"]["sha256"]}
        code, checked = dispatch(self.commission, "POST", "/verify", document)
        self.assertEqual(code, 200)
        self.assertEqual(checked["payload_bytes"], 6)

    def test_budget_and_tile_inventory_fail_before_publication(self):
        for targets, error in ((["anchor", "detail"], "requires 8 bytes"), (["missing"], "registered tile"),
                               (["detail", "detail"], "unique")):
            with self.subTest(wide=targets), self.assertRaisesRegex(ValueError, error):
                self.commission.pack(self.spec, "invalid", self.blocks, targets)
        self.assertEqual(self.commission.catalog.revisions(), [])

    def test_quality_route_compares_actual_payload_to_sources(self):
        self.commission.pack(self.spec, "compact", self.blocks, [])
        payload = {**self.fixture(), "revision": "compact", "query": {"tile": "detail", "features": [0, 1, 0, 0]}}
        status, check = dispatch(self.commission, "POST", "/quality", payload)
        self.assertEqual(status, 200)
        self.assertTrue(check["matches_issued"])
        self.assertEqual(check["score_error_bound"], "8")
        self.assertEqual(check["sign_changes"], [{"tile": "detail", "coordinates": [1, 2]}])

    def test_slice_replay_and_report_use_normalized_cells(self):
        reshaped = tuple(fragments(EXAMPLES / "sliced.jsonl"))
        sliced = self.commission.report(self.spec, reshaped)
        original = self.commission.report(self.spec, self.blocks)
        self.assertEqual(sliced["reduction"]["cells"], original["reduction"]["cells"])
        self.assertEqual(sliced["reduction"]["duplicates"], 1)
        self.assertEqual(sliced["reduction"]["masked"], 2)
        self.assertTrue(self.commission.replay(self.spec, reshaped, [1, 3])["passes"])

    def test_control_routes_and_small_diagnostics(self):
        routes = dispatch(self.commission, "GET", "/routes", None)[1]
        self.assertIn("/install", routes["POST"])
        self.assertEqual(dispatch(self.commission, "GET", "/healthz", None), (200, {"ok": True}))
        self.assertEqual(dispatch(self.commission, "POST", "/install", None)[0], 400)
        self.assertEqual(dispatch(self.commission, "GET", "/unknown", None)[0], 404)
        self.assertTrue(fuzz(3, 129)["equivalent"])
        self.assertGreater(bench(17, 2)["peak_bytes"], 0)

    def test_report_support_and_polarity_remain_independent(self):
        ordinary = self.commission.report(self.spec, self.blocks)
        observed = ordinary["polarity"]
        self.assertEqual(observed["detail"], {"positive": 3, "negative": 1, "zero": 0, "uncovered": 0,
                                              "total_support": 12})
        partial = self.commission.report(self.spec, self.blocks[:2])["polarity"]
        self.assertEqual(partial["detail"]["uncovered"], 4)
        self.assertEqual(partial["detail"]["zero"], 0)

    def test_existing_revision_conflict_cannot_move_a_device(self):
        self.commission.pack(self.spec, "candidate", self.blocks, [])
        self.commission.devices.register("in-service", "v2")
        self.commission.devices.activate("in-service", "candidate")
        change = {**self.fixture(), "revision": "candidate", "wide": ["detail"]}
        code, error = dispatch(self.commission, "POST", "/pack", change)
        self.assertEqual(code, 409)
        self.assertIn("different payload", error["error"])
        served = Commission(self.home).devices.lookup("in-service", "detail", "ordinary")
        self.assertEqual(served["values"], ["119", "0", "0", "17"])
        self.assertEqual(self.commission.catalog.revisions(), ["candidate"])
