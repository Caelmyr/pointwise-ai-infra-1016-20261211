import unittest
from fractions import Fraction as Q

from edge_lattice.merge.service import compare, reduce, replay_cuts, source_disagreement, support_map, tightest_support
from edge_lattice.merge.sums import Reducer
from edge_lattice.tiles.contracts import Blueprint, Fragment, Shape


def fragment(who, data, *, shift=0, offset=0, support=1, tile="a"):
    return Fragment(who, tile, offset, shift, support, tuple(data), "base")


class TestMerge(unittest.TestCase):
    def setUp(self):
        self.spec = Blueprint("base", (Shape("a", 5, Q(3), False),), 5)

    def test_shift_and_support_are_applied_before_normalization(self):
        result = reduce(self.spec, [fragment("large", [7, 5, 3, -1, 2], support=2),
                                    fragment("small", [2, 4, -2, 2, -2], shift=-1)])
        self.assertEqual(result.to_vectors()["a"], (Q(5), Q(4), Q(5, 3), Q(-1, 3), Q(1)))
        self.assertTrue(all(cell.support == 3 for cell in result.by_tile["a"]))
        self.assertEqual(result.as_dict()["cells"]["a"][2], {"support": 3, "weighted": "5", "mean": "5/3"})

    def test_prime_tail_equivalent_to_one_large_piece(self):
        one = [fragment("first", [7, -2, 3, 5, 9]), fragment("second", [None, 2, 9, 6, 7], shift=-2)]
        report = replay_cuts(self.spec, one[::-1], [1, 2, 3, 4, 7])
        self.assertTrue(report["passes"])
        self.assertEqual([x["width"] for x in report["outcomes"]], [1, 2, 3, 4, 7])

    def test_retry_matches_support_and_dequantized_value(self):
        first = fragment("unit", [1, 2, 3, 4, 5], support=2)
        retry = fragment("unit", [4, 6], shift=-1, support=2, offset=1)
        result = reduce(self.spec, [first, retry])
        self.assertEqual(result.duplicates, 2)
        self.assertEqual(result.to_vectors()["a"], (1, 2, 3, 4, 5))
        self.assertEqual(result.sources, {"unit": 5})

    def test_conflicting_fragment_does_not_leave_partial_cells(self):
        reducer = Reducer(self.spec)
        reducer.include(fragment("unit", [None, None, 3, 4, None]))
        ready = reducer.result()
        for data, support in (([15, 2, 4, 4, 12], 1), ([1, 2, 3, 4, 5], 2)):
            with self.subTest(data=data, support=support), self.assertRaisesRegex(ValueError, "conflicting retry"):
                reducer.include(fragment("unit", data, support=support))
            self.assertEqual(reducer.result(), ready)

    def test_empty_coverage_is_reported_as_spans(self):
        result = reduce(self.spec, [fragment("unit", [None, None, 3, None, None], support=3)])
        self.assertEqual(result.masked, 4)
        self.assertEqual(support_map(result)["a"], {"levels": {"0": 4, "3": 1}, "uncovered": [[0, 2], [3, 5]]})
        self.assertEqual(tightest_support(result)[0]["least_coordinates"], [0, 1, 3, 4])
        self.assertIsNone(result.by_tile["a"][0].mean)
        with self.assertRaisesRegex(ValueError, "missing support"):
            result.to_vectors()

    def test_disagreement_and_support_delta_are_distinct(self):
        west = fragment("west", [1, 0, 0], offset=2)
        east = fragment("east", [0, 1, 1], offset=2, support=2)
        edits = compare(reduce(self.spec, [west]), reduce(self.spec, [west, east]))
        self.assertEqual(edits[0], {"tile": "a", "axis": 2, "support_delta": 2, "mean_delta": "-2/3"})
        evidence = source_disagreement(self.spec, [west, east])
        self.assertEqual(len(evidence), 3)
        self.assertEqual(evidence[0], {"tile": "a", "cell": 2, "min": "0", "max": "1"})

    def test_out_of_shape_fragment_cannot_be_truncated(self):
        with self.assertRaisesRegex(ValueError, "exceeds"):
            reduce(self.spec, [fragment("tmp", [1, 0, None], offset=3)])
        with self.assertRaisesRegex(ValueError, "unknown tile"):
            reduce(self.spec, [fragment("tmp", [1], tile="another")])

    def test_complete_consensus_does_not_require_identical_units(self):
        left = fragment("unit", [2, 6, -10, 14, 18], support=5, shift=-1)
        right = fragment("other", [4, 12, -20, 28, 36], support=3, shift=-2)
        numeric = reduce(self.spec, [right, left])
        self.assertEqual(numeric.to_vectors()["a"], (1, 3, -5, 7, 9))
        self.assertEqual(numeric.sources, {"other": 5, "unit": 5})
        self.assertEqual(source_disagreement(self.spec, [right, left]), [])
        self.assertEqual(support_map(numeric)["a"], {"levels": {"8": 5}, "uncovered": []})
