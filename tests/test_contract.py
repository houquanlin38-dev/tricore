# -*- coding: utf-8 -*-
"""介面契約測試（企劃書第 8 頁「JSON Schema 契約先行」）。

不依賴第三方 jsonschema 套件：
1. 驗證 schemas/ 下所有 JSON Schema 檔案本身合法且含 required/properties；
2. 對實際 API 回應做關鍵欄位契約檢查，確保前後端合約不漂移。
"""
import json
import unittest
from pathlib import Path

from tricore.audit import AuditLogger
from tricore.server import handle_api

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"


class TestSchemaFiles(unittest.TestCase):
    def test_all_schema_files_are_valid(self):
        files = sorted(SCHEMA_DIR.glob("*.json"))
        self.assertGreaterEqual(len(files), 3, "至少要有 3 個 JSON Schema 契約檔")
        for path in files:
            with self.subTest(file=path.name):
                schema = json.loads(path.read_text(encoding="utf-8"))
                self.assertIn("properties", schema)
                self.assertIsInstance(schema.get("required"), list)
                self.assertTrue(schema["required"])


class TestResponseContract(unittest.TestCase):
    def setUp(self):
        self.audit = AuditLogger(path=None)

    def call(self, method, path, body=None):
        return handle_api(method, path, body, self.audit)

    def test_decision_contract_keys(self):
        _, data = self.call("POST", "/api/decide", {
            "screen": "TRANSFER", "user_segment": "YOUTH",
            "is_new_payee": True, "transfer_amount": 30000,
        })
        decision = data["decision"]
        for key in ("action", "lock_submit_seconds", "allow_llm_explanation",
                    "matched_rules", "reason"):
            self.assertIn(key, decision)
        self.assertIsInstance(decision["matched_rules"], list)
        self.assertIsInstance(decision["lock_submit_seconds"], int)

    def test_risk_contract_keys(self):
        _, data = self.call("POST", "/api/transfer/score", {
            "screen": "TRANSFER", "user_segment": "YOUTH",
            "is_new_payee": True, "transfer_amount": 30000,
        })
        for key in ("score", "level", "level_label", "items",
                    "blocked_by_hard_rule", "decision", "recommendation"):
            self.assertIn(key, data)
        self.assertIsInstance(data["items"], list)

    def test_loan_contract_keys(self):
        _, data = self.call("POST", "/api/loan/calc", {
            "principal": 120000, "annual_rate": 12, "months": 12,
            "method": "EQUAL_INSTALLMENT",
        })
        for key in ("method", "method_label", "principal", "annual_rate", "months",
                    "total_interest", "total_payment", "schedule_preview"):
            self.assertIn(key, data)

    def test_savings_task_contract_keys(self):
        _, data = self.call("POST", "/api/savings/create", {
            "task_id": "t", "title": "任務", "goal_amount": 10000,
        })
        task = data["task"]
        for key in ("task_id", "title", "goal_amount", "saved_amount", "state",
                    "progress", "progress_percent", "badges", "badge_names"):
            self.assertIn(key, task)


if __name__ == "__main__":
    unittest.main()
