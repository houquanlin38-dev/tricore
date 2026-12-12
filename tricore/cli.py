# -*- coding: utf-8 -*-
"""TriCore 命令列演示（零依賴，無需啟動伺服器即可跑完整原型劇本）。

用法：
    python -m tricore.cli demo
    python -m tricore.cli decide --json '{"screen":"TRANSFER","user_segment":"YOUTH",...}'
    python -m tricore.cli loan --principal 120000 --rate 12 --months 12 --method EQUAL_PRINCIPAL
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Dict

from .audit import AuditLogger
from .engine import decide_intervention
from .llm import explain_loan
from .loan import assess_eligibility, calculate_loan, detect_agency_scam
from .models import parse_signal
from .risk import score_transfer
from .savings import create_task, deposit, get_profile, start_task

try:  # Windows 終端機中文輸出
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

LINE = "=" * 72
THIN = "-" * 72


def _print_decision(title: str, raw: Dict[str, Any], audit: AuditLogger) -> None:
    print(f"\n【{title}】")
    sig = parse_signal(raw)
    decision = decide_intervention(sig)
    audit.log("CLI_DEMO", {"signal": sig.to_dict(), "decision": decision["action"]})
    print(f"  輸入訊號：{json.dumps(sig.to_dict(), ensure_ascii=False)}")
    print(f"  觸發動作：{decision['action']}")
    print(f"  命中規則：{', '.join(decision['matched_rules']) or '（無）'}")
    print(f"  冷卻秒數：{decision['lock_submit_seconds']} 秒（{sig.user_segment}）")
    print(f"  說明：{decision['reason']}")
    # 風險評分表僅適用於轉帳畫面
    if sig.screen == "TRANSFER":
        risk = score_transfer(sig)
        print(f"  風險評分：{risk['score']} 分 / {risk['level_label']}（硬規則阻斷：{risk['blocked_by_hard_rule']}）")
        for item in risk["items"]:
            print(f"    - [{item['points']:+d}] {item['label']}：{item['detail']}")


def run_demo() -> int:
    audit = AuditLogger(path=None)  # 演示只寫記憶體，不污染 logs/

    print(LINE)
    print("  TriCore · AI 金融教練原型演示（對應企劃書三大模組 + 四層架構）")
    print(LINE)

    # 模組 2：支付防詐（青年 / 熟齡分眾緩衝）
    _print_decision(
        "模組 2｜支付防詐：青年首次轉帳 30,000 元且金額改了 3 次",
        {
            "screen": "TRANSFER", "user_segment": "YOUTH", "is_new_payee": True,
            "transfer_amount": 30000, "amount_edits": 3, "dwell_seconds": 12,
            "gru_scam_prob": 0.42, "gru_help_prob": 0.1,
        },
        audit,
    )
    _print_decision(
        "模組 2｜支付防詐：熟齡同樣情境（冷卻緩衝延長為 5 秒）",
        {
            "screen": "TRANSFER", "user_segment": "SENIOR", "is_new_payee": True,
            "transfer_amount": 30000, "amount_edits": 3, "dwell_seconds": 12,
            "gru_scam_prob": 0.42,
        },
        audit,
    )
    _print_decision(
        "模組 2｜支付防詐：GRU 模型機率 0.78（模型兜底，即使金額未達門檻）",
        {
            "screen": "TRANSFER", "user_segment": "YOUTH", "is_new_payee": False,
            "transfer_amount": 5000, "amount_edits": 0, "gru_scam_prob": 0.78,
        },
        audit,
    )

    # 模組 3：貸款教練觸發
    _print_decision(
        "模組 3｜貸款教練：試算頁停留 30 秒（猶豫辨識）",
        {
            "screen": "LOAN_CALC", "user_segment": "YOUTH",
            "dwell_seconds": 30, "gru_help_prob": 0.4,
        },
        audit,
    )

    # 模組 1：儲蓄任務鏈
    print("\n" + THIN)
    print("【模組 1｜儲蓄任務鏈：青年徽章回饋 vs 熟齡大字提醒】")
    for segment, amounts in (("YOUTH", [3000, 4000, 3000]), ("SENIOR", [5000, 5000])):
        task = create_task(f"T-{segment}", "應急金儲蓄任務", 10000)
        start_task(task)
        profile = get_profile(segment)
        print(f"  -- {profile['label']}（字級倍率 {profile['font_scale']}、冷卻 {profile['cooldown_seconds']}s）--")
        for amt in amounts:
            task, feedback = deposit(task, amt, segment=segment)
            print(f"    存入 {amt:,.0f} 元 → 狀態 {task.state}｜{feedback['title']}")
            print(f"      {feedback['message']}")
        print(f"    徽章：{', '.join(task.badge_names) or '（尚無）'}")

    # 模組 3：本息試算
    print("\n" + THIN)
    print("【模組 3｜貸款教練：本息試算（本金 120,000、年利率 12%、12 期）】")
    for method in ("EQUAL_INSTALLMENT", "EQUAL_PRINCIPAL"):
        calc = calculate_loan(120000, 12, 12, method)
        print(f"  -- {calc['method_label']} --")
        if method == "EQUAL_INSTALLMENT":
            print(f"    每月固定還款 {calc['monthly_payment']:,.2f} 元｜總利息 {calc['total_interest']:,.2f}｜總還款 {calc['total_payment']:,.2f}")
        else:
            print(f"    首月 {calc['first_month_payment']:,.2f}｜末月 {calc['last_month_payment']:,.2f}｜總利息 {calc['total_interest']:,.2f}｜總還款 {calc['total_payment']:,.2f}")
        explain = explain_loan(calc, "等額本息 白話說明", audit=audit)
        print(f"    白話說明（來源：{explain['source']}）：{explain['text']}")

    # 防代辦話術
    print("\n" + THIN)
    print("【模組 3｜防代辦話術偵測】")
    scam_text = "我可以幫你代辦貸款，保證包過，只要先繳 3000 元手續費，再把驗證碼給我代接電話。"
    result = detect_agency_scam(scam_text)
    print(f"  輸入：{scam_text}")
    print(f"  結果：{result['level_label']}（{result['level']}）")
    for hit in result["hits"]:
        print(f"    - 命中「{hit['keyword']}」：{hit['advice']}")
    print(f"  處置：{result['correct_action']}")

    # 信用養成
    print("\n" + THIN)
    print("【模組 3｜資格不足 → 信用養成替代方案卡】")
    elig = assess_eligibility(income_monthly=28000, credit_score=640, debt_ratio=0.55, overdue_months=1)
    print(f"  結論：{elig['level_label']}")
    for reason in elig["reasons"]:
        print(f"    - {reason}")
    for step in elig["coaching"]:
        print(f"    {step['step']}. {step['title']}：{step['detail']}")

    # 稽核日誌
    print("\n" + THIN)
    print(f"【LAYER 04｜稽核日誌（本次演示共 {len(audit.all())} 筆，最近 5 筆）】")
    for entry in audit.tail(5):
        print(f"  #{entry['seq']:03d} {entry['ts']} {entry['event']}")

    print("\n" + LINE)
    print("  演示結束。啟動網頁版：python -m tricore.server 後開啟 http://127.0.0.1:8000")
    print(LINE)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tricore", description="TriCore AI 金融教練原型")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("demo", help="執行完整互動劇本演示")

    p_decide = sub.add_parser("decide", help="對一筆 JSON 行為訊號執行決策引擎")
    p_decide.add_argument("--json", required=True, help="BehaviorSignal JSON 字串")

    p_loan = sub.add_parser("loan", help="本息試算")
    p_loan.add_argument("--principal", type=float, required=True)
    p_loan.add_argument("--rate", type=float, required=True, help="年利率（%）")
    p_loan.add_argument("--months", type=int, required=True)
    p_loan.add_argument("--method", default="EQUAL_INSTALLMENT", choices=["EQUAL_INSTALLMENT", "EQUAL_PRINCIPAL"])

    args = parser.parse_args(argv)
    if args.command == "demo" or args.command is None:
        return run_demo()
    if args.command == "decide":
        sig = parse_signal(json.loads(args.json))
        print(json.dumps(decide_intervention(sig), ensure_ascii=False, indent=2))
        return 0
    if args.command == "loan":
        print(json.dumps(calculate_loan(args.principal, args.rate, args.months, args.method), ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
