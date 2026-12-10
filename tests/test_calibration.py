import unittest
from fractions import Fraction as Q

from edge_lattice.calibration.errors import certify, tile_error
from edge_lattice.calibration.service import (capability_matrix, contrast, dot_error_bound, eligible_tiles,
                                              geometry_report, plan_options, require_ordinary, risk_summary)
from edge_lattice.codec.service import encode
from edge_lattice.tiles.contracts import Blueprint, Shape


class TestCalibration(unittest.TestCase):
    def setUp(self):
        self.spec = Blueprint("base", (Shape("a", 4, Q(0), False), Shape("detail", 4, Q(8), True)), 6)
        self.tiles = {"a": tuple(map(Q, (6, 3, 0, -2))), "detail": tuple(map(Q, (113, 1, -7, 9)))}

    def evidence(self, width):
        offsets, artifact = encode(self.tiles, {"a": 4, "detail": width})
        return certify(self.spec, self.tiles, offsets, artifact)

    def test_coarse_error_and_fine_capacity(self):
        evidence = self.evidence(4)
        detail = evidence.tiles["detail"]
        self.assertEqual((detail.largest, detail.total), (8, 22))
        self.assertEqual(detail.flipped, (1, 2))
        self.assertEqual(eligible_tiles(evidence, "ordinary"), ["a", "detail"])
        self.assertEqual(eligible_tiles(evidence, "fine"), [])
        self.assertEqual(eligible_tiles(self.evidence(8), "fine"), ["detail"])

    def test_format_frontier_distinguishes_quality_and_compatibility(self):
        options = plan_options(self.spec, self.tiles)
        result = capability_matrix(options, {"v1": {4}, "v2": {4, 8}})
        self.assertEqual([row["payload"] for row in result], [4, 6, 8])
        self.assertEqual([row["fits"] for row in result], [True, True, False])
        self.assertEqual([row["compatible"] for row in result], [["v1", "v2"], ["v2"], ["v2"]])
        self.assertEqual([row["fine_tiles"] for row in result], [[], ["detail"], ["detail"]])

    def test_zero_drift_on_unconfigured_tile_is_not_fine_entitlement(self):
        exact = self.evidence(8)
        self.assertEqual(exact.tiles["a"].largest, 0)
        self.assertFalse(exact.tiles["a"].fine)
        self.assertTrue(exact.tiles["detail"].fine)
        self.assertEqual(risk_summary(exact)["sign_changes"], [])

    def test_bound_uses_absolute_mass_and_complete_shape(self):
        packet = self.evidence(4)
        self.assertEqual(dot_error_bound(packet, "detail", [-1, "1/2", 2, 0]), 28)
        with self.assertRaisesRegex(ValueError, "shape"):
            dot_error_bound(packet, "detail", [1, 2])
        with self.assertRaisesRegex(ValueError, "not in"):
            dot_error_bound(packet, "other", [1])

    def test_certificate_refuses_missing_and_unsafe_tiles(self):
        tiles, data = encode(self.tiles, {"a": 4, "detail": 4})
        tight = Blueprint("base", (Shape("a", 4, Q(0), False), Shape("detail", 4, Q(7), True)), 6)
        with self.assertRaisesRegex(ValueError, "limit exceeded for detail"):
            require_ordinary(certify(tight, self.tiles, tiles, data))
        del tiles["detail"]
        with self.assertRaisesRegex(ValueError, "complete registered"):
            certify(self.spec, self.tiles, tiles, data)
        with self.assertRaisesRegex(ValueError, "shape"):
            tile_error(tight.shapes[1], (1,), (1, 2))

    def test_contrast_and_geometry_pin_actual_cost(self):
        changed = self.tiles | {"detail": (Q(119), Q(0), Q(0), Q(17))}
        comparison = contrast(self.spec, changed, self.tiles)
        self.assertEqual([row["tile"] for row in comparison], ["detail"])
        self.assertEqual(comparison[0]["mean_abs"], "11/2")
        details = geometry_report(self.evidence(4), {"detail": 2, "a": 2})
        self.assertEqual(details[1]["error_per_byte"], "11")
        self.assertEqual(risk_summary(self.evidence(4))["worst_tile"], {"tile": "detail", "error": "8"})

    def test_fine_certification_uses_actual_decoded_values(self):
        storage, data = encode(self.tiles, {"a": 4, "detail": 8})
        modified = bytearray(data)
        modified[storage["detail"]["offset"] + 1] = 0
        report = certify(self.spec, self.tiles, storage, bytes(modified))
        self.assertTrue(report.ordinary)
        self.assertFalse(report.tiles["detail"].fine)
        self.assertEqual(report.tiles["detail"].largest, 1)
        self.assertEqual(report.tiles["detail"].flipped, (1,))
