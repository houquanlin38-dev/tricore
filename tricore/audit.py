# -*- coding: utf-8 -*-
"""LAYER 04 稽核日誌：完整記錄觸發訊號、命中規則與最終決策（JSONL）。

* 寫入檔案：每行一筆 JSON（JSON Lines），便於 git 版本化與日後分析。
* 同時保留最近 ``max_memory`` 筆於記憶體，供 ``GET /api/audit`` 即時檢視。
* 執行緒安全（server 使用 ThreadingHTTPServer）。
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from typing import Any, Dict, List, Optional


class AuditLogger:
    def __init__(self, path: Optional[str] = None, max_memory: int = 500):
        self.path = path
        self.max_memory = max_memory
        self._lock = threading.Lock()
        self._mem: List[Dict[str, Any]] = []
        if path:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)

    def log(self, event_type: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        entry: Dict[str, Any] = {
            "seq": len(self._mem) + 1,
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "event": event_type,
            "id": uuid.uuid4().hex[:12],
        }
        if payload:
            entry.update(payload)
        with self._lock:
            self._mem.append(entry)
            if len(self._mem) > self.max_memory:
                self._mem = self._mem[-self.max_memory:]
            if self.path:
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def tail(self, n: int = 50) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._mem[-n:])

    def all(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._mem)

    def clear(self) -> None:
        with self._lock:
            self._mem.clear()
