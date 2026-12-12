# -*- coding: utf-8 -*-
"""TriCore 零第三方依賴 HTTP 服務（前後端分離的後端）。

* 以 Python 標準庫 ``http.server`` 實作 REST API 並託管 ``web/`` 靜態前端。
* 業務邏輯集中在 :func:`handle_api`（純函式，可直接被單元測試呼叫），
  HTTP Handler 只負責解析請求、序列化回應與靜態檔案。
* 啟動：``python -m tricore.server``（預設 http://127.0.0.1:8000）

API 一覽：
    GET  /api/health
    POST /api/decide
    POST /api/transfer/score
    POST /api/transfer/confirm
    POST /api/savings/create | /start | /deposit
    POST /api/loan/calc | /agency-check | /eligibility | /explain
    GET  /api/audit?n=50
"""
from __future__ import annotations

import json
import mimetypes
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlsplit, parse_qs

from .audit import AuditLogger
from .engine import ACTION_SCAM_GUARD, decide_intervention
from .llm import explain_loan
from .loan import assess_eligibility, calculate_loan, detect_agency_scam
from .models import parse_signal
from .risk import score_transfer
from .savings import (
    SavingsTask,
    create_task,
    deposit,
    get_profile,
    start_task,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = PROJECT_ROOT / "web"
DEFAULT_AUDIT_PATH = PROJECT_ROOT / "logs" / "audit.jsonl"

# 讓 Windows 終端機也能正確印出中文
try:  # pragma: no cover - 平台相關
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


# ---------------------------------------------------------------------------
# 無狀態業務處理（測試可直接呼叫，不需開 port）
# ---------------------------------------------------------------------------
def _task_from_dict(data: Dict[str, Any]) -> SavingsTask:
    return SavingsTask(
        task_id=str(data.get("task_id", "")),
        title=str(data.get("title", "")),
        goal_amount=float(data.get("goal_amount", 0) or 0),
        saved_amount=float(data.get("saved_amount", 0) or 0),
        state=str(data.get("state", "LOCKED")),
        deposits=list(data.get("deposits", []) or []),
        badges=list(data.get("badges", []) or []),
        streak_days=int(data.get("streak_days", 0) or 0),
    )


def handle_api(
    method: str,
    path: str,
    body: Optional[Dict[str, Any]],
    audit: AuditLogger,
) -> Tuple[int, Dict[str, Any]]:
    """處理一筆 API 請求，回傳 ``(HTTP 狀態碼, 回應 dict)``。"""
    parsed = urlsplit(path)
    route = parsed.path
    query = parse_qs(parsed.query)
    body = body or {}

    try:
        # ---- 健康檢查 ----
        if method == "GET" and route == "/api/health":
            return 200, {
                "status": "ok",
                "service": "tricore",
                "version": "1.0.0",
                "layers": ["frontend", "trigger-gate", "controlled-llm-rag", "audit"],
            }

        # ---- 稽核日誌 ----
        if method == "GET" and route == "/api/audit":
            n = int(query.get("n", ["50"])[0])
            return 200, {"entries": audit.tail(n)}

        # ---- 行為觸發決策 ----
        if method == "POST" and route == "/api/decide":
            sig = parse_signal(body)
            decision = decide_intervention(sig)
            audit.log("DECIDE", {"signal": sig.to_dict(), "decision": decision})
            return 200, {"signal": sig.to_dict(), "decision": decision}

        # ---- 轉帳風險評分 ----
        if method == "POST" and route == "/api/transfer/score":
            sig = parse_signal(body)
            result = score_transfer(sig)
            audit.log(
                "TRANSFER_SCORE",
                {"signal": sig.to_dict(), "score": result["score"], "level": result["level"]},
            )
            return 200, result

        # ---- 轉帳冷卻後二次確認（交易閘門）----
        if method == "POST" and route == "/api/transfer/confirm":
            sig = parse_signal(body.get("signal") if isinstance(body.get("signal"), dict) else body)
            decision = decide_intervention(sig)
            risk = score_transfer(sig)

            if decision["action"] != ACTION_SCAM_GUARD:
                entry = audit.log(
                    "TRANSFER_CONFIRM",
                    {"result": "ALLOWED_NO_GUARD", "signal": sig.to_dict()},
                )
                return 200, {
                    "status": "CONFIRMED",
                    "blocked": False,
                    "audit_id": entry["id"],
                    "decision": decision,
                }

            errors = []
            if not body.get("cooldown_elapsed"):
                errors.append("冷卻時間尚未結束，請等待倒數完成")
            if not body.get("acknowledged"):
                errors.append("請勾選「已核對收款人姓名、帳號與金額」")
            purpose = str(body.get("purpose_answer", "") or "").strip()
            if len(purpose) < 4:
                errors.append("請完成交易目的釐清（至少輸入 4 個字）")

            if errors:
                audit.log(
                    "TRANSFER_CONFIRM_DENIED",
                    {"errors": errors, "signal": sig.to_dict(), "decision": decision},
                )
                return 409, {"status": "DENIED", "errors": errors, "decision": decision, "risk": risk}

            entry = audit.log(
                "TRANSFER_CONFIRM",
                {
                    "result": "CONFIRMED_AFTER_GUARD",
                    "purpose": purpose,
                    "signal": sig.to_dict(),
                    "decision": decision,
                    "risk_score": risk["score"],
                },
            )
            return 200, {
                "status": "CONFIRMED",
                "blocked": True,
                "audit_id": entry["id"],
                "decision": decision,
                "risk": risk,
                "message": "已完成冷卻、目的釐清與二次確認，交易由您顯式確認送出（原型不實際扣款）。",
            }

        # ---- 儲蓄任務鏈 ----
        if method == "POST" and route == "/api/savings/create":
            task = create_task(
                str(body.get("task_id", "TASK")),
                str(body.get("title", "我的儲蓄任務")),
                body.get("goal_amount", 0),
            )
            segment = str(body.get("segment", "YOUTH"))
            audit.log("SAVINGS_CREATE", {"task": task.to_dict(), "segment": segment})
            return 200, {"task": task.to_dict(), "profile": get_profile(segment)}

        if method == "POST" and route == "/api/savings/start":
            task = _task_from_dict(body.get("task", {}))
            start_task(task)
            return 200, {"task": task.to_dict()}

        if method == "POST" and route == "/api/savings/deposit":
            task = _task_from_dict(body.get("task", {}))
            segment = str(body.get("segment", "YOUTH"))
            task, feedback = deposit(task, body.get("amount"), segment=segment, day=body.get("day"))
            audit.log(
                "SAVINGS_DEPOSIT",
                {"task_id": task.task_id, "amount": body.get("amount"),
                 "saved": task.saved_amount, "state": task.state, "segment": segment},
            )
            return 200, {"task": task.to_dict(), "feedback": feedback, "profile": get_profile(segment)}

        # ---- 貸款教練 ----
        if method == "POST" and route == "/api/loan/calc":
            result = calculate_loan(
                body.get("principal"),
                body.get("annual_rate"),
                body.get("months"),
                body.get("method", "EQUAL_INSTALLMENT"),
            )
            audit.log(
                "LOAN_CALC",
                {"method": result["method"], "principal": result["principal"],
                 "annual_rate": result["annual_rate"], "months": result["months"],
                 "monthly_payment": result.get("monthly_payment") or result.get("first_month_payment")},
            )
            return 200, result

        if method == "POST" and route == "/api/loan/agency-check":
            result = detect_agency_scam(str(body.get("text", "") or ""))
            audit.log("LOAN_AGENCY_CHECK", {"is_suspicious": result["is_suspicious"], "level": result["level"]})
            return 200, result

        if method == "POST" and route == "/api/loan/eligibility":
            result = assess_eligibility(
                income_monthly=body.get("income_monthly"),
                credit_score=body.get("credit_score"),
                debt_ratio=body.get("debt_ratio"),
                overdue_months=body.get("overdue_months", 0),
            )
            audit.log("LOAN_ELIGIBILITY", {"eligible": result["eligible"], "level": result["level"]})
            return 200, result

        if method == "POST" and route == "/api/loan/explain":
            calc = body.get("calc")
            if not isinstance(calc, dict):
                calc = calculate_loan(
                    body.get("principal"),
                    body.get("annual_rate"),
                    body.get("months"),
                    body.get("method", "EQUAL_INSTALLMENT"),
                )
            result = explain_loan(calc, str(body.get("query", "")), audit=audit)
            return 200, result

        return 404, {"error": f"找不到 API 路由：{method} {route}"}

    except ValueError as exc:
        audit.log("API_VALIDATION_ERROR", {"route": route, "error": str(exc)})
        return 400, {"error": str(exc)}
    except KeyError as exc:
        return 400, {"error": f"缺少必要欄位：{exc}"}
    except Exception as exc:  # pragma: no cover - 防禦性後端
        audit.log("API_INTERNAL_ERROR", {"route": route, "error_type": type(exc).__name__, "error": str(exc)[:200]})
        return 500, {"error": f"伺服器內部錯誤：{type(exc).__name__}"}


# ---------------------------------------------------------------------------
# HTTP Handler 與伺服器
# ---------------------------------------------------------------------------
def _guess_mime(path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(path))
    if mime:
        return mime
    return "application/octet-stream"


def make_handler(audit: AuditLogger, web_dir: Path = WEB_DIR):
    web_root = web_dir.resolve()

    class TriCoreHandler(BaseHTTPRequestHandler):
        server_version = "TriCore/1.0"

        def log_message(self, fmt: str, *args: Any) -> None:  # 安靜一點的存取日誌
            sys.stderr.write("[tricore] %s - %s\n" % (self.address_string(), fmt % args))

        def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()
            self.wfile.write(raw)

        def _send_static(self, rel_path: str) -> None:
            if rel_path in ("", "/"):
                rel_path = "index.html"
            target = (web_root / rel_path.lstrip("/")).resolve()
            # 防路徑穿越：解析後必須仍在 web_root 之下
            if web_root not in target.parents and target != web_root:
                self._send_json(403, {"error": "禁止存取 web 目錄以外的檔案"})
                return
            if not target.is_file():
                self._send_json(404, {"error": f"找不到靜態檔案：{rel_path}"})
                return
            raw = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", _guess_mime(target) + "; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(raw)

        def do_OPTIONS(self) -> None:  # CORS 預檢
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self) -> None:
            route = urlsplit(self.path).path
            if route.startswith("/api/"):
                status, payload = handle_api("GET", self.path, None, audit)
                self._send_json(status, payload)
            else:
                self._send_static(route)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", 0) or 0)
            raw = self.rfile.read(length) if length > 0 else b""
            try:
                body = json.loads(raw.decode("utf-8")) if raw else {}
                if not isinstance(body, dict):
                    raise ValueError("請求體必須是 JSON 物件")
            except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
                self._send_json(400, {"error": f"JSON 解析失敗：{exc}"})
                return
            status, payload = handle_api("POST", self.path, body, audit)
            self._send_json(status, payload)

    return TriCoreHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    *,
    audit: Optional[AuditLogger] = None,
    web_dir: Path = WEB_DIR,
) -> ThreadingHTTPServer:
    audit = audit or AuditLogger(path=str(DEFAULT_AUDIT_PATH))
    httpd = ThreadingHTTPServer((host, port), make_handler(audit, web_dir))
    httpd.allow_reuse_address = True
    return httpd


def main(argv: Optional[list[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="TriCore 零依賴 HTTP 服務")
    parser.add_argument("--host", default="127.0.0.1", help="監聽位址（預設 127.0.0.1）")
    parser.add_argument("--port", type=int, default=8000, help="連接埠（預設 8000）")
    parser.add_argument("--no-audit-file", action="store_true", help="只寫記憶體日誌，不寫 logs/audit.jsonl")
    args = parser.parse_args(argv)

    audit = AuditLogger(path=None if args.no_audit_file else str(DEFAULT_AUDIT_PATH))
    httpd = create_server(args.host, args.port, audit=audit)
    print("=" * 64)
    print("  TriCore · AI 金融教練原型服務已啟動")
    print(f"  前端介面：http://{args.host}:{args.port}/")
    print(f"  健康檢查：http://{args.host}:{args.port}/api/health")
    print(f"  稽核日誌：{DEFAULT_AUDIT_PATH if not args.no_audit_file else '(僅記憶體)'}")
    print("  按 Ctrl+C 停止服務")
    print("=" * 64)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n服務已停止。")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
