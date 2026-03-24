from __future__ import annotations

from django.test import SimpleTestCase

from apps.rrf import reciprocal_rank_fusion


class ReciprocalRankFusionTests(SimpleTestCase):
    def test_fusion_prefers_items_seen_in_multiple_rankings(self):
        ranking_a = [
            {"source_url": "https://example.com/a", "title": "A"},
            {"source_url": "https://example.com/b", "title": "B"},
        ]
        ranking_b = [
            {"source_url": "https://example.com/b", "title": "B alt"},
            {"source_url": "https://example.com/c", "title": "C"},
        ]

        fused = reciprocal_rank_fusion(
            [ranking_a, ranking_b],
            key=lambda item: str(item.get("source_url", "")),
            top_k=3,
        )

        self.assertEqual(
            [row.get("source_url") for row in fused],
            [
                "https://example.com/b",
                "https://example.com/a",
                "https://example.com/c",
            ],
        )

    def test_fusion_ignores_duplicate_keys_inside_single_ranking(self):
        fused = reciprocal_rank_fusion(
            [
                [
                    {"source_url": "https://example.com/a", "title": "first"},
                    {"source_url": "https://example.com/a", "title": "duplicate"},
                ]
            ],
            key=lambda item: str(item.get("source_url", "")),
        )

        self.assertEqual(len(fused), 1)
        self.assertEqual(fused[0].get("title"), "first")
