# -*- coding: utf-8 -*-
"""風險評分表測試：分數、等級、可解釋明細與硬規則閘門對齊。"""
import unittest

from tricore.models import parse_signal
from tricore.risk import score_transfer


def make_signal(**overrides):
    base = dict(
        screen="TRANSFER", user_segment="YOUTH", is_new_payee=False,
        transfer_amount=0, amount_edits=0, dwell_seconds=0,
        gru_scam_prob=0.0, gru_help_prob=0.0,
    )
    base.update(overrides)
    return parse_signal(base)


class TestRiskScoring(unittest.TestCase):
    def test_high_risk_critical_and_blocked(self):
        r = score_transfer(make_signal(
            is_new_payee=True, transfer_amount=30000, amount_edits=3,
            dwell_seconds=30, gru_scam_prob=0.8,
        ))
        self.assertGreaterEqual(r["score"], 70)
        self.assertEqual(r["level"], "CRITICAL")
        self.assertTrue(r["blocked_by_hard_rule"])
        self.assertEqual(r["decision"]["action"], "SCAM_GUARD_INTERVENE")
        # 每個加分項都要有 code / label / points / detail
        self.assertTrue(all({"code", "label", "points", "detail"} <= set(i) for i in r["items"]))
        self.assertGreaterEqual(len(r["items"]), 4)

    def test_low_risk_not_blocked(self):
        r = score_transfer(make_signal(transfer_amount=100, is_new_payee=False))
        self.assertEqual(r["level"], "LOW")
        self.assertFalse(r["blocked_by_hard_rule"])
        self.assertEqual(r["decision"]["action"], "NONE")

    def test_medium_level_band(self):
        # 新收款人 30 分 → MEDIUM（25–49）
        r = score_transfer(make_signal(is_new_payee=True, transfer_amount=100))
        self.assertEqual(r["score"], 30)
        self.assertEqual(r["level"], "MEDIUM")

    def test_score_is_sum_of_items(self):
        r = score_transfer(make_signal(
            is_new_payee=True, transfer_amount=30000, amount_edits=3,
        ))
        self.assertEqual(r["score"], sum(i["points"] for i in r["items"]))

    def test_recommendation_present(self):
        r = score_transfer(make_signal(is_new_payee=True, transfer_amount=30000))
        self.assertTrue(r["recommendation"])


if __name__ == "__main__":
    unittest.main()
