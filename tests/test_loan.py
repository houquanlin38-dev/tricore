# -*- coding: utf-8 -*-
"""貸款教練測試：本息試算數值、邊界輸入、防代辦話術、信用養成。"""
import unittest

from tricore.loan import (
    assess_eligibility,
    calculate_loan,
    detect_agency_scam,
    equal_installment,
    equal_principal,
)


class TestEqualPrincipal(unittest.TestCase):
    def test_known_values(self):
        # 本金 120,000、年利率 12%（月利率 1%）、12 期：
        # 每月本金 10,000；首月利息 1,200、末月利息 100；
        # 總利息 = 100*(12+11+...+1) = 7,800。
        r = equal_principal(120000, 12, 12)
        self.assertEqual(r["monthly_principal"], 10000.0)
        self.assertEqual(r["first_month_payment"], 11200.0)
        self.assertEqual(r["last_month_payment"], 10100.0)
        self.assertEqual(r["total_interest"], 7800.0)
        self.assertEqual(r["total_payment"], 127800.0)
        self.assertEqual(len(r["schedule_preview"]), 3)

    def test_schedule_remaining_decreases(self):
        r = equal_principal(120000, 12, 12)
        first, second, third = r["schedule_preview"]
        self.assertGreater(first["remaining"], second["remaining"])
        self.assertGreater(second["remaining"], third["remaining"])


class TestEqualInstallment(unittest.TestCase):
    def test_known_values(self):
        r = equal_installment(120000, 12, 12)
        self.assertEqual(r["monthly_payment"], 10661.85)
        self.assertEqual(r["total_interest"], 7942.26)
        self.assertEqual(r["total_payment"], 127942.26)

    def test_zero_interest_rate_no_division_by_zero(self):
        r = equal_installment(120000, 0, 12)
        self.assertEqual(r["monthly_payment"], 10000.0)
        self.assertEqual(r["total_interest"], 0.0)
        self.assertEqual(r["total_payment"], 120000.0)

    def test_monthly_payment_covers_principal_plus_interest(self):
        r = equal_installment(500000, 3.6, 36)
        self.assertGreater(r["monthly_payment"], 500000 / 36)
        self.assertGreater(r["total_interest"], 0)


class TestLoanValidation(unittest.TestCase):
    def test_zero_and_negative_principal_rejected(self):
        with self.assertRaises(ValueError):
            calculate_loan(0, 12, 12)
        with self.assertRaises(ValueError):
            calculate_loan(-1000, 12, 12)

    def test_negative_rate_rejected(self):
        with self.assertRaises(ValueError):
            calculate_loan(10000, -1, 12)

    def test_invalid_months_rejected(self):
        for months in (0, -12, 12.5, "abc", None):
            with self.assertRaises(ValueError):
                calculate_loan(10000, 12, months)

    def test_unknown_method_rejected(self):
        with self.assertRaises(ValueError):
            calculate_loan(10000, 12, 12, "UNKNOWN")


class TestAgencyScam(unittest.TestCase):
    def test_detect_high_risk_script(self):
        text = "我可以幫你代辦貸款，保證包過，只要先繳 3000 元手續費，再把驗證碼給我代接電話。"
        r = detect_agency_scam(text)
        self.assertTrue(r["is_suspicious"])
        self.assertEqual(r["level"], "HIGH")
        keywords = {h["keyword"] for h in r["hits"]}
        self.assertIn("代辦", keywords)
        self.assertIn("包過", keywords)
        self.assertIn("先繳手續費", keywords)
        self.assertIn("驗證碼", keywords)
        self.assertIn("165", r["correct_action"])

    def test_clean_text(self):
        r = detect_agency_scam("我想了解一般房貸的利率與申請流程。")
        self.assertFalse(r["is_suspicious"])
        self.assertEqual(r["level"], "LOW")

    def test_empty_text(self):
        r = detect_agency_scam("")
        self.assertFalse(r["is_suspicious"])


class TestEligibility(unittest.TestCase):
    def test_qualified(self):
        r = assess_eligibility(
            income_monthly=50000, credit_score=750, debt_ratio=0.3, overdue_months=0
        )
        self.assertTrue(r["eligible"])
        self.assertEqual(r["level"], "READY")
        self.assertEqual(r["coaching"], [])

    def test_unqualified_returns_coaching_steps(self):
        r = assess_eligibility(
            income_monthly=28000, credit_score=640, debt_ratio=0.55, overdue_months=1
        )
        self.assertFalse(r["eligible"])
        self.assertEqual(r["level"], "BUILD_CREDIT")
        self.assertGreaterEqual(len(r["reasons"]), 3)
        self.assertEqual(len(r["coaching"]), 4)
        self.assertEqual([s["step"] for s in r["coaching"]], [1, 2, 3, 4])

    def test_missing_income_flagged(self):
        r = assess_eligibility(credit_score=800, debt_ratio=0.2)
        self.assertFalse(r["eligible"])
        self.assertTrue(any("收入" in x for x in r["reasons"]))


if __name__ == "__main__":
    unittest.main()
