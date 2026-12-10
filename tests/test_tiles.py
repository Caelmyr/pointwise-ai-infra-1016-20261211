import json
import unittest
from fractions import Fraction as Q
from pathlib import Path
from tempfile import TemporaryDirectory

from edge_lattice.tiles.service import (blueprint, check_seed, fragments, parse_blueprint, parse_fragment, reslice,
                                        revision_layout, source_inventory)


class TestTiles(unittest.TestCase):
    def setUp(self):
        self.spec = {"revision": "base", "payload_budget": 2, "tiles": [
            {"key": "z", "length": 3, "fine": True, "tolerance": "1/3"}, {"key": "a", "length": 1, "tolerance": 0}]}
        self.wire = {"source": "first", "tile": "z", "base": "base", "offset": 0, "shift": -2,
                     "support": 8, "codes": [1, None, -9]}

    def test_plan_is_canonical_and_has_exact_tolerance(self):
        plan = parse_blueprint(self.spec)
        self.assertEqual(plan.cells, 4)
        self.assertEqual([tile.key for tile in plan.shapes], ["a", "z"])
        self.assertEqual(plan.shape("z").tolerance, Q(1, 3))
        self.assertEqual(parse_blueprint(plan.as_dict()), plan)
        with self.assertRaisesRegex(ValueError, "unknown tile"):
            plan.shape("other")

    def test_blueprint_rejects_duplicate_tile_and_bad_tolerances(self):
        for value in (-1, False, "1/0", None, []):
            damaged = {**self.spec, "tiles": [{"key": "a", "length": 3, "tolerance": value}]}
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_blueprint(damaged)
        duplicate = {**self.spec, "tiles": [self.spec["tiles"][0]] * 2}
        with self.assertRaisesRegex(ValueError, "specification"):
            parse_blueprint(duplicate)

    def test_units_and_padding_survive_roundtrip(self):
        fragment = parse_fragment(self.wire)
        self.assertEqual(list(fragment.valid()), [(0, Q(1, 4)), (2, Q(-9, 4))])
        self.assertEqual(parse_fragment(fragment.as_dict()), fragment)
        slices = tuple(reslice([fragment], 2))
        self.assertEqual([(item.offset, item.data) for item in slices], [(0, (1, None)), (2, (-9,))])
        self.assertEqual([x for item in slices for x in item.valid()], list(fragment.valid()))

    def test_fragment_checks_declared_ranges_and_code_types(self):
        for changes in ({"offset": 4095}, {"codes": [False]}, {"shift": -17}, {"support": 0},
                        {"source": "../aux"}, {"base": ""}, {"codes": [65535]}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                parse_fragment({**self.wire, **changes})

    def test_window_inventory_keeps_transport_origins(self):
        items = [parse_fragment(self.wire), parse_fragment({**self.wire, "base": "prior"})]
        self.assertEqual(source_inventory(items)["first"],
                         {"produced": 4, "masked": 2, "bases": ["base", "prior"], "tiles": ["z"]})
        self.assertEqual(revision_layout(items)["prior"]["z"], {"frames": 1, "active_cells": 2, "masked_cells": 1})

    def test_file_ingest_preserves_record_number_in_errors(self):
        with TemporaryDirectory() as directory:
            primary = Path(directory) / "blueprint.json"
            primary.write_text(json.dumps(self.spec), encoding="utf-8")
            self.assertEqual(blueprint(primary).cells, 4)
            record = Path(directory) / "worker.jsonl"
            record.write_text(json.dumps(self.wire) + "\n\n{\n", encoding="utf-8")
            iterator = fragments(record)
            self.assertEqual(next(iterator).source, "first")
            with self.assertRaisesRegex(ValueError, "line 3"):
                next(iterator)

    def test_seed_enforces_every_registered_tile_and_shape(self):
        spec = parse_blueprint(self.spec)
        self.assertEqual(check_seed(spec, {"a": [0], "z": ["3/2", -1, 0]})["z"], (Q(3, 2), -1, 0))
        for invalid in ({"z": [1, 2, 3]}, {"a": [0], "z": [1]}, {"a": [0], "z": [None, 0, 0]}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                check_seed(spec, invalid)

    def test_file_limit_and_exact_integer_identifiers_do_not_truncate_cells(self):
        layout = {**self.wire, "source": "000017", "support": 1 << 24, "shift": 16, "codes": [32767]}
        frame = parse_fragment(layout)
        self.assertEqual(frame.source, "000017")
        self.assertEqual(list(frame.valid()), [(0, Q(32767 * (1 << 16)))])
        with self.assertRaisesRegex(ValueError, "positive"):
            tuple(reslice([frame], 0))
