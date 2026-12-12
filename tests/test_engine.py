# -*- coding: utf-8 -*-
"""行為觸發引擎測試：逐條對齊企劃書第 7 頁偽碼與第 10 頁邊界要求。"""
import unittest

from tricore.engine import (
    ACTION_LOAN_COACH,
    ACTION_NONE,
    ACTION_SCAM_GUARD,
    decide_intervention,
)
from tricore.models import parse_signal


def make_signal(**overrides):
    base = dict(
        screen="TRANSFER",
        user_segment="YOUTH",
        is_new_payee=False,
        transfer_amount=0,
        amount_edits=0,
        dwell_seconds=0,
        gru_scam_prob=0.0,
        gru_help_prob=0.0,
    )
    base.update(overrides)
    return parse_signal(base)


class TestDecideIntervention(unittest.TestCase):
    def test_normal_signal_no_intervention(self):
        d = decide_intervention(make_signal())
        self.assertEqual(d["action"], ACTION_NONE)
        self.assertEqual(d["lock_submit_seconds"], 0)
        self.assertFalse(d["allow_llm_explanation"])
        self.assertEqual(d["matched_rules"], [])

    # ---- 第一層：硬性高風險防詐規則 ----
    def test_large_amount_threshold_is_inclusive(self):
        # 30,000 為臨界值，企劃書使用 >=，必須觸發
        d = decide_intervention(make_signal(is_new_payee=True, transfer_amount=30000))
        self.assertEqual(d["action"], ACTION_SCAM_GUARD)
        self.assertIn("R1_NEW_PAYEE_LARGE_AMOUNT", d["matched_rules"])

        # 29,999 未達門檻，且無其他命中
        d2 = decide_intervention(make_signal(is_new_payee=True, transfer_amount=29999))
        self.assertEqual(d2["action"], ACTION_NONE)

    def test_edits_threshold_is_inclusive(self):
        d = decide_intervention(make_signal(is_new_payee=True, transfer_amount=100, amount_edits=3))
        self.assertEqual(d["action"], ACTION_SCAM_GUARD)
        self.assertIn("R2_NEW_PAYEE_REPEATED_EDITS", d["matched_rules"])

        d2 = decide_intervention(make_signal(is_new_payee=True, transfer_amount=100, amount_edits=2))
        self.assertEqual(d2["action"], ACTION_NONE)

    def test_new_payee_is_required_for_hard_rule(self):
        # 金額很大但不是新收款人，硬規則不觸發（模型機率也低）
        d = decide_intervention(make_signal(is_new_payee=False, transfer_amount=50000))
        self.assertEqual(d["action"], ACTION_NONE)

    def test_gru_scam_prob_threshold_inclusive(self):
        d = decide_intervention(make_signal(gru_scam_prob=0.75))
        self.assertEqual(d["action"], ACTION_SCAM_GUARD)
        self.assertIn("R3_GRU_SCAM_PROB_HIGH", d["matched_rules"])

        d2 = decide_intervention(make_signal(gru_scam_prob=0.74))
        self.assertEqual(d2["action"], ACTION_NONE)

    def test_gru_prob_rule_matches_ppt_pseudocode_without_screen_guard(self):
        # 忠實保留企劃書偽碼 `high_risk or sig.gru_scam_prob >= 0.75`：
        # 模型機率規則為全域兜底，即使不在轉帳畫面也會介入。
        d = decide_intervention(make_signal(screen="HOME", gru_scam_prob=0.9))
        self.assertEqual(d["action"], ACTION_SCAM_GUARD)

    def test_segment_specific_lock_seconds(self):
        youth = decide_intervention(
            make_signal(is_new_payee=True, transfer_amount=30000, user_segment="YOUTH")
        )
        senior = decide_intervention(
            make_signal(is_new_payee=True, transfer_amount=30000, user_segment="SENIOR")
        )
        self.assertEqual(youth["lock_submit_seconds"], 3)
        self.assertEqual(senior["lock_submit_seconds"], 5)

    def test_scam_guard_allows_llm_explanation(self):
        d = decide_intervention(make_signal(is_new_payee=True, transfer_amount=30000))
        self.assertTrue(d["allow_llm_explanation"])

    # ---- 第二層：貸款試算猶豫辨識 ----
    def test_loan_dwell_threshold_inclusive(self):
        d = decide_intervention(make_signal(screen="LOAN_CALC", dwell_seconds=25))
        self.assertEqual(d["action"], ACTION_LOAN_COACH)
        self.assertIn("R4_LOAN_LONG_DWELL", d["matched_rules"])

        d2 = decide_intervention(make_signal(screen="LOAN_CALC", dwell_seconds=24))
        self.assertEqual(d2["action"], ACTION_NONE)

    def test_loan_help_prob_threshold_inclusive(self):
        d = decide_intervention(make_signal(screen="LOAN_CALC", gru_help_prob=0.70))
        self.assertEqual(d["action"], ACTION_LOAN_COACH)
        self.assertIn("R5_GRU_HELP_PROB_HIGH", d["matched_rules"])

    def test_loan_coach_does_not_lock_submit(self):
        d = decide_intervention(make_signal(screen="LOAN_CALC", dwell_seconds=30))
        self.assertEqual(d["lock_submit_seconds"], 0)
        self.assertTrue(d["allow_llm_explanation"])

    def test_loan_rules_not_triggered_on_transfer_screen(self):
        # 轉帳畫面即使停留久、求助機率高，也不應誤觸發貸款教練
        d = decide_intervention(
            make_signal(screen="TRANSFER", dwell_seconds=30, gru_help_prob=0.9)
        )
        self.assertEqual(d["action"], ACTION_NONE)

    def test_hard_rule_takes_precedence_over_loan_coach(self):
        # 同一筆訊號同時命中第一層 GRU 詐騙兜底（全域規則）與第二層貸款猶豫時，
        # 第一層防詐必須優先回傳 SCAM_GUARD_INTERVENE。
        d = decide_intervention(
            make_signal(
                screen="LOAN_CALC",
                gru_scam_prob=0.8,
                dwell_seconds=30,
                gru_help_prob=0.9,
            )
        )
        self.assertEqual(d["action"], ACTION_SCAM_GUARD)
        self.assertIn("R3_GRU_SCAM_PROB_HIGH", d["matched_rules"])


class TestParseSignalValidation(unittest.TestCase):
    def test_missing_fields_get_defaults_and_warnings(self):
        s = parse_signal({})
        self.assertEqual(s.screen, "OTHER")
        self.assertEqual(s.user_segment, "YOUTH")
        self.assertEqual(s.transfer_amount, 0.0)
        self.assertEqual(s.amount_edits, 0)
        self.assertTrue(s.warnings)

    def test_strict_mode_raises_on_missing(self):
        with self.assertRaises(ValueError):
            parse_signal({}, strict=True)

    def test_zero_amount_is_allowed(self):
        s = parse_signal(
            {"screen": "TRANSFER", "user_segment": "YOUTH", "transfer_amount": 0}
        )
        self.assertEqual(s.transfer_amount, 0.0)

    def test_negative_amount_rejected(self):
        with self.assertRaises(ValueError):
            parse_signal(
                {"screen": "TRANSFER", "user_segment": "YOUTH", "transfer_amount": -1}
            )

    def test_negative_edits_rejected(self):
        with self.assertRaises(ValueError):
            parse_signal(
                {"screen": "TRANSFER", "user_segment": "YOUTH", "amount_edits": -2}
            )

    def test_probability_out_of_range_rejected(self):
        with self.assertRaises(ValueError):
            parse_signal(
                {"screen": "TRANSFER", "user_segment": "YOUTH", "gru_scam_prob": 1.5}
            )
        with self.assertRaises(ValueError):
            parse_signal(
                {"screen": "TRANSFER", "user_segment": "YOUTH", "gru_help_prob": -0.1}
            )

    def test_non_numeric_amount_rejected(self):
        with self.assertRaises(ValueError):
            parse_signal(
                {"screen": "TRANSFER", "user_segment": "YOUTH", "transfer_amount": "abc"}
            )

    def test_unknown_segment_falls_back_to_youth(self):
        s = parse_signal({"screen": "TRANSFER", "user_segment": "XXX"})
        self.assertEqual(s.user_segment, "YOUTH")
        self.assertTrue(any("user_segment" in w for w in s.warnings))


if __name__ == "__main__":
    unittest.main()
