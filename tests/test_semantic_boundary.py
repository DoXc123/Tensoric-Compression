"""Small offline fixtures for the public boundary intervention."""
import unittest

from competition.semantic import boundary_probe as probe


class BoundaryTests(unittest.TestCase):
    def test_move_preserves_order_and_inputs(self):
        packets = [["A"], ["B", "C"], ["D"]]
        source = dict(A="A", B="BB", C="C", D="DD")
        shifted = probe.move_cut(packets, source, 0, 3, len)
        self.assertEqual(packets, [["A"], ["B", "C"], ["D"]])
        self.assertEqual(shifted, [["A", "B"], ["C"], ["D"]])
        self.assertEqual(sum(packets, []), sum(shifted, []))
        with self.assertRaises(ValueError):
            probe.move_cut(packets, source, 0, 2, len)
        with self.assertRaises(ValueError):
            probe.move_cut(packets, source, 1, 5, len)

    def test_any_sufficient_chain_keeps_case_local(self):
        packets = [["A", "B"], ["C"]]
        self.assertTrue(probe.layout([["A.0"], ["C.0"]], packets)["split"])
        local = probe.layout([["A.0"], ["C.0", "B.3"]], packets)
        self.assertEqual(local, {"split": False, "together": [1]})

    def test_resolve_doi_before_counting_edges(self):
        papers = [dict(id="A", doi="a", cites=["b", "external"]),
                  dict(id="B", doi="b", cites=[])]
        self.assertEqual(probe.edges(papers), [("A", "B")])

    def test_selection_accounts_for_skips(self):
        self.assertEqual(probe.select(["A", "B", "C"], dict(A=7, B=9, C=3), 10),
                         (["A", "C"], 10))
