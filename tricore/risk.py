# -*- coding: utf-8 -*-
"""支付防詐風險評分表（企劃書第 5 頁「風險評分表與冷卻阻斷頁」）。

分數為可解釋的加權累計，每個加分項都對應一條可稽核的規則；
是否強制阻斷仍以 :func:`tricore.engine.decide_intervention` 的硬規則閘門為準，
本模組負責把風險高低與命中原因攤開給使用者與稽核日誌。
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Dict, List

from .engine import (
    AMOUNT_EDITS_THRESHOLD,
    LARGE_AMOUNT_THRESHOLD,
    SCAM_PROB_THRESHOLD,
    decide_intervention,
)
from .models import BehaviorSignal


@dataclass
class RiskItem:
    code: str
    label: str
    points: int
    detail: str


def score_transfer(sig: BehaviorSignal) -> Dict[str, Any]:
    """對一筆轉帳行為訊號打分，回傳分數、等級、明細與硬規則決策。"""
    items: List[RiskItem] = []
    score = 0

    if sig.is_new_payee:
        items.append(RiskItem("S1_NEW_PAYEE", "新收款人", 30, "首次轉帳給此收款人"))
        score += 30

    amount = sig.transfer_amount
    if amount >= LARGE_AMOUNT_THRESHOLD:
        items.append(
            RiskItem(
                "S2_LARGE_AMOUNT", "大額轉帳", 30,
                f"金額 {amount:,.0f} 元 ≥ {LARGE_AMOUNT_THRESHOLD:,} 元",
            )
        )
        score += 30
    elif amount >= 10_000:
        items.append(
            RiskItem("S2_MID_AMOUNT", "中額轉帳", 15, f"金額 {amount:,.0f} 元介於 10,000–29,999 元")
        )
        score += 15
    elif amount >= 5_000:
        items.append(
            RiskItem("S2_SMALL_AMOUNT", "較大金額", 8, f"金額 {amount:,.0f} 元介於 5,000–9,999 元")
        )
        score += 8

    if sig.amount_edits >= AMOUNT_EDITS_THRESHOLD:
        items.append(
            RiskItem(
                "S3_REPEATED_EDITS", "金額反覆修改", 20,
                f"已修改 {sig.amount_edits} 次（≥{AMOUNT_EDITS_THRESHOLD}）",
            )
        )
        score += 20
    elif sig.amount_edits >= 1:
        items.append(RiskItem("S3_EDITS", "金額曾修改", 8, f"已修改 {sig.amount_edits} 次"))
        score += 8

    if sig.dwell_seconds >= 25:
        items.append(RiskItem("S4_LONG_DWELL", "停留猶豫", 10, f"轉帳頁停留 {sig.dwell_seconds:.0f} 秒"))
        score += 10

    if sig.gru_scam_prob >= SCAM_PROB_THRESHOLD:
        items.append(
            RiskItem("S5_GRU_HIGH", "模型高風險", 25, f"GRU 詐騙機率 {sig.gru_scam_prob:.2f}")
        )
        score += 25
    elif sig.gru_scam_prob >= 0.5:
        items.append(
            RiskItem("S5_GRU_MID", "模型中風險", 10, f"GRU 詐騙機率 {sig.gru_scam_prob:.2f}")
        )
        score += 10

    if score >= 70:
        level, level_label = "CRITICAL", "極高風險"
    elif score >= 50:
        level, level_label = "HIGH", "高風險"
    elif score >= 25:
        level, level_label = "MEDIUM", "中風險"
    else:
        level, level_label = "LOW", "低風險"

    decision = decide_intervention(sig)
    blocked = decision["action"] == "SCAM_GUARD_INTERVENE"

    if blocked:
        recommendation = "觸發強制閘門：請完成冷卻等待、交易目的釐清與二次確認後再送出。"
    elif level == "LOW":
        recommendation = "風險較低，仍建議核對收款人姓名、帳號與金額後再確認。"
    else:
        recommendation = "建議暫停轉帳，先以官方管道核實交易目的與收款人身份。"

    return {
        "score": score,
        "level": level,
        "level_label": level_label,
        "items": [asdict(i) for i in items],
        "blocked_by_hard_rule": blocked,
        "decision": decision,
        "recommendation": recommendation,
    }
