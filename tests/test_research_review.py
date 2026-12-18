"""Small independent checks for the offline citation grouping control."""
import unittest

from competition.research_review import citation_packets


class CitationPacketsTest(unittest.TestCase):
    papers = [
        {"id": "a", "doi": "doi/1", "cites": ["doi/3"], "tokens": 6},
        {"id": "b", "doi": "doi/2", "cites": [], "tokens": 5},
        {"id": "c", "doi": "doi/3", "cites": [], "tokens": 2},
        {"id": "d", "doi": "doi/4", "cites": ["doi/3"], "tokens": 2},
    ]

    def test_resolves_dois_and_keeps_incoming_links_with_target(self):
        edges, packets = citation_packets(self.papers, cap=10)
        self.assertEqual(edges, [("a", "c"), ("d", "c")])
        self.assertEqual(packets, [
            {"papers": ["a", "c", "d"], "source_tokens": 10},
            {"papers": ["b"], "source_tokens": 5},
        ])

    def test_rejects_oversized_component(self):
        with self.assertRaisesRegex(ValueError, "exceeds"):
            citation_packets(self.papers, cap=9)
