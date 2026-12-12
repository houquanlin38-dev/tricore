# -*- coding: utf-8 -*-
"""LAYER 04 稽核日誌測試：記憶體、JSONL 檔案、容量上限。"""
import json
import os
import tempfile
import unittest

from tricore.audit import AuditLogger


class TestAuditLogger(unittest.TestCase):
    def test_memory_tail_and_all(self):
        a = AuditLogger(path=None)
        for i in range(3):
            a.log("EVENT", {"i": i})
        self.assertEqual(len(a.all()), 3)
        self.assertEqual(a.tail(2)[-1]["i"], 2)
        self.assertEqual(a.tail(1)[0]["i"], 2)

    def test_jsonl_file_written(self):
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "logs", "audit.jsonl")
        a = AuditLogger(path=path)
        a.log("DECIDE", {"action": "NONE"})
        a.log("TRANSFER_CONFIRM", {"result": "CONFIRMED"})

        self.assertTrue(os.path.exists(path))
        with open(path, encoding="utf-8") as f:
            lines = [json.loads(line) for line in f.read().splitlines() if line.strip()]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]["event"], "DECIDE")
        self.assertEqual(lines[1]["result"], "CONFIRMED")
        self.assertIn("ts", lines[0])
        self.assertIn("id", lines[0])

    def test_max_memory_keeps_latest(self):
        a = AuditLogger(path=None, max_memory=2)
        for i in range(5):
            a.log("E", {"i": i})
        self.assertEqual(len(a.all()), 2)
        self.assertEqual([e["i"] for e in a.all()], [3, 4])

    def test_clear(self):
        a = AuditLogger(path=None)
        a.log("E", {})
        a.clear()
        self.assertEqual(a.all(), [])


if __name__ == "__main__":
    unittest.main()
