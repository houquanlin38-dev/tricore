# -*- coding: utf-8 -*-
"""HTTP API 測試：業務處理函式 handle_api + 真實 ThreadingHTTPServer 冒煙測試。"""
import http.client
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from tricore.audit import AuditLogger
from tricore.server import create_server, handle_api


def high_risk_signal(**overrides):
    sig = {
        "screen": "TRANSFER", "user_segment": "YOUTH", "is_new_payee": True,
        "transfer_amount": 30000, "amount_edits": 3, "dwell_seconds": 12,
        "gru_scam_prob": 0.42, "gru_help_prob": 0.1,
    }
    sig.update(overrides)
    return sig


class TestHandleApi(unittest.TestCase):
    def setUp(self):
        self.audit = AuditLogger(path=None)

    def call(self, method, path, body=None):
        return handle_api(method, path, body, self.audit)

    def test_health(self):
        status, data = self.call("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "ok")
        self.assertIn("layers", data)

    def test_decide_endpoint(self):
        status, data = self.call("POST", "/api/decide", high_risk_signal())
        self.assertEqual(status, 200)
        self.assertEqual(data["decision"]["action"], "SCAM_GUARD_INTERVENE")
        self.assertEqual(data["decision"]["lock_submit_seconds"], 3)

    def test_decide_validation_error_returns_400(self):
        status, data = self.call("POST", "/api/decide", {"transfer_amount": -5})
        self.assertEqual(status, 400)
        self.assertIn("error", data)

    def test_transfer_score_endpoint(self):
        status, data = self.call("POST", "/api/transfer/score", high_risk_signal())
        self.assertEqual(status, 200)
        self.assertEqual(data["level"], "CRITICAL")
        self.assertTrue(data["blocked_by_hard_rule"])

    def test_confirm_denied_before_cooldown(self):
        body = {
            "signal": high_risk_signal(),
            "cooldown_elapsed": False,
            "acknowledged": True,
            "purpose_answer": "轉給家人的生活費",
        }
        status, data = self.call("POST", "/api/transfer/confirm", body)
        self.assertEqual(status, 409)
        self.assertEqual(data["status"], "DENIED")
        self.assertTrue(any("冷卻" in e for e in data["errors"]))

    def test_confirm_denied_short_purpose(self):
        body = {
            "signal": high_risk_signal(),
            "cooldown_elapsed": True,
            "acknowledged": True,
            "purpose_answer": "abc",
        }
        status, data = self.call("POST", "/api/transfer/confirm", body)
        self.assertEqual(status, 409)
        self.assertTrue(any("目的釐清" in e for e in data["errors"]))

    def test_confirm_denied_without_ack(self):
        body = {
            "signal": high_risk_signal(),
            "cooldown_elapsed": True,
            "acknowledged": False,
            "purpose_answer": "轉給家人的生活費",
        }
        status, data = self.call("POST", "/api/transfer/confirm", body)
        self.assertEqual(status, 409)
        self.assertTrue(any("勾選" in e for e in data["errors"]))

    def test_confirm_guard_success(self):
        body = {
            "signal": high_risk_signal(),
            "cooldown_elapsed": True,
            "acknowledged": True,
            "purpose_answer": "轉給家人的生活費，已透過電話確認本人",
        }
        status, data = self.call("POST", "/api/transfer/confirm", body)
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "CONFIRMED")
        self.assertTrue(data["blocked"])
        self.assertIn("audit_id", data)

    def test_confirm_non_guard_allowed(self):
        body = {
            "signal": {"screen": "TRANSFER", "user_segment": "YOUTH",
                       "is_new_payee": False, "transfer_amount": 100},
            "cooldown_elapsed": True, "acknowledged": True, "purpose_answer": "一般轉帳",
        }
        status, data = self.call("POST", "/api/transfer/confirm", body)
        self.assertEqual(status, 200)
        self.assertFalse(data["blocked"])

    def test_savings_create_deposit_flow(self):
        status, data = self.call("POST", "/api/savings/create", {
            "task_id": "t1", "title": "應急金", "goal_amount": 10000, "segment": "YOUTH",
        })
        self.assertEqual(status, 200)
        task = data["task"]
        self.assertEqual(task["state"], "LOCKED")

        status, data = self.call("POST", "/api/savings/deposit", {
            "task": task, "amount": 10000, "segment": "YOUTH",
        })
        self.assertEqual(status, 200)
        self.assertEqual(data["task"]["state"], "BADGE_UNLOCKED")
        self.assertIn("feedback", data)

    def test_loan_calc_endpoint(self):
        status, data = self.call("POST", "/api/loan/calc", {
            "principal": 120000, "annual_rate": 12, "months": 12,
            "method": "EQUAL_PRINCIPAL",
        })
        self.assertEqual(status, 200)
        self.assertEqual(data["total_interest"], 7800.0)

    def test_loan_calc_invalid_returns_400(self):
        status, data = self.call("POST", "/api/loan/calc", {
            "principal": 0, "annual_rate": 12, "months": 12,
        })
        self.assertEqual(status, 400)

    def test_agency_check_endpoint(self):
        status, data = self.call("POST", "/api/loan/agency-check", {
            "text": "幫你代辦保證包過，先繳手續費",
        })
        self.assertEqual(status, 200)
        self.assertTrue(data["is_suspicious"])

    def test_eligibility_endpoint(self):
        status, data = self.call("POST", "/api/loan/eligibility", {
            "income_monthly": 28000, "credit_score": 640,
            "debt_ratio": 0.55, "overdue_months": 1,
        })
        self.assertEqual(status, 200)
        self.assertFalse(data["eligible"])
        self.assertEqual(len(data["coaching"]), 4)

    def test_audit_endpoint_records_events(self):
        self.call("POST", "/api/decide", high_risk_signal())
        status, data = self.call("GET", "/api/audit?n=10")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(data["entries"]), 1)
        self.assertEqual(data["entries"][-1]["event"], "DECIDE")

    def test_unknown_route_404(self):
        status, _ = self.call("GET", "/api/does-not-exist")
        self.assertEqual(status, 404)


class TestHTTPServerSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.audit = AuditLogger(path=os.path.join(cls.tmp, "audit.jsonl"))
        cls.httpd = create_server("127.0.0.1", 0, audit=cls.audit)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def _get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as r:
            return r.status, r.read()

    def _post(self, path, obj):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(obj).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_health_over_http(self):
        status, body = self._get("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "ok")

    def test_index_served(self):
        status, body = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn("TriCore", body.decode("utf-8"))

    def test_static_assets_served(self):
        for path in ("/styles.css", "/app.js"):
            status, body = self._get(path)
            self.assertEqual(status, 200, path)
            self.assertTrue(len(body) > 100)

    def test_decide_over_http_senior_lock(self):
        status, data = self._post("/api/decide", high_risk_signal(user_segment="SENIOR"))
        self.assertEqual(status, 200)
        self.assertEqual(data["decision"]["lock_submit_seconds"], 5)

    def test_path_traversal_blocked(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", "/../../../../Windows/win.ini")
        resp = conn.getresponse()
        self.assertIn(resp.status, (403, 404))
        conn.close()


if __name__ == "__main__":
    unittest.main()
