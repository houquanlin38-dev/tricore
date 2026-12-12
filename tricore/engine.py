# -*- coding: utf-8 -*-
"""行為觸發引擎（LAYER 02 核心）。

規則優先、確定性兜底：即使輕量 GRU 模型失準，硬性規則仍守住防詐底線。

``decide_intervention`` 與企劃書第 7 頁偽碼逐行對齊，回傳字典保留企劃書
原始三個鍵：``action`` / ``lock_submit_seconds`` / ``allow_llm_explanation``，
另外擴充 ``matched_rules``（命中規則清單）與 ``reason`` 供 LAYER 04 稽核。

動作列舉：
    * ``SCAM_GUARD_INTERVENE``：支付防詐介入，強制冷卻 + 二次確認
    * ``LOAN_COACH``：貸款教練主動引導（不鎖定送出）
    * ``NONE``：不介入
"""
from __future__ import annotations

from typing import Any, Dict, List

from .models import BehaviorSignal

# ---- 企劃書第 7 頁給定的閾值（集中管理，便於測試與稽核）----
LARGE_AMOUNT_THRESHOLD = 30_000   # 高風險轉帳金額門檻（含臨界值，>=）
AMOUNT_EDITS_THRESHOLD = 3        # 金額修改次數門檻（>=）
SCAM_PROB_THRESHOLD = 0.75        # GRU 詐騙機率門檻（>=）
LOAN_DWELL_THRESHOLD = 25         # 貸款試算停留秒數門檻（>=）
HELP_PROB_THRESHOLD = 0.70        # GRU 求助機率門檻（>=）
LOCK_SECONDS_SENIOR = 5           # 熟齡高風險冷卻緩衝（企劃書：延長至 5 秒）
LOCK_SECONDS_YOUTH = 3            # 青年高風險冷卻緩衝（企劃書：3 秒）

ACTION_NONE = "NONE"
ACTION_SCAM_GUARD = "SCAM_GUARD_INTERVENE"
ACTION_LOAN_COACH = "LOAN_COACH"


def lock_seconds_for(segment: str) -> int:
    """分眾參數化緩衝：熟齡 5 秒、青年 3 秒。"""
    return LOCK_SECONDS_SENIOR if segment == "SENIOR" else LOCK_SECONDS_YOUTH


def _scam_reason(sig: BehaviorSignal, high_risk: bool) -> str:
    parts: List[str] = []
    if high_risk:
        if sig.transfer_amount >= LARGE_AMOUNT_THRESHOLD:
            parts.append(
                f"新收款人且金額 {sig.transfer_amount:,.0f} 元達 "
                f"{LARGE_AMOUNT_THRESHOLD:,} 元門檻"
            )
        if sig.amount_edits >= AMOUNT_EDITS_THRESHOLD:
            parts.append(
                f"金額已修改 {sig.amount_edits} 次（≥{AMOUNT_EDITS_THRESHOLD}）"
            )
    if sig.gru_scam_prob >= SCAM_PROB_THRESHOLD:
        parts.append(
            f"輕量 GRU 詐騙機率 {sig.gru_scam_prob:.2f} ≥ {SCAM_PROB_THRESHOLD:.2f}"
        )
    return "；".join(parts) or "命中高風險防詐規則"


def decide_intervention(sig: BehaviorSignal) -> Dict[str, Any]:
    """根據行為訊號決定介入動作（純函式，無副作用，方便測試與審計）。"""

    # ===== 第一層：硬性高風險防詐規則優先（確定性兜底）=====
    high_risk = (
        sig.screen == "TRANSFER"
        and sig.is_new_payee
        and (
            sig.transfer_amount >= LARGE_AMOUNT_THRESHOLD
            or sig.amount_edits >= AMOUNT_EDITS_THRESHOLD
        )
    )

    matched_rules: List[str] = []
    if (
        sig.screen == "TRANSFER"
        and sig.is_new_payee
        and sig.transfer_amount >= LARGE_AMOUNT_THRESHOLD
    ):
        matched_rules.append("R1_NEW_PAYEE_LARGE_AMOUNT")
    if (
        sig.screen == "TRANSFER"
        and sig.is_new_payee
        and sig.amount_edits >= AMOUNT_EDITS_THRESHOLD
    ):
        matched_rules.append("R2_NEW_PAYEE_REPEATED_EDITS")
    if sig.gru_scam_prob >= SCAM_PROB_THRESHOLD:
        matched_rules.append("R3_GRU_SCAM_PROB_HIGH")

    if high_risk or sig.gru_scam_prob >= SCAM_PROB_THRESHOLD:
        return {
            "action": ACTION_SCAM_GUARD,
            "lock_submit_seconds": lock_seconds_for(sig.user_segment),
            "allow_llm_explanation": True,
            "matched_rules": matched_rules,
            "reason": _scam_reason(sig, high_risk),
            "user_segment": sig.user_segment,
        }

    # ===== 第二層：貸款試算猶豫辨識 =====
    loan_hesitation = sig.screen == "LOAN_CALC" and (
        sig.dwell_seconds >= LOAN_DWELL_THRESHOLD
        or sig.gru_help_prob >= HELP_PROB_THRESHOLD
    )
    if loan_hesitation:
        loan_rules: List[str] = []
        if sig.dwell_seconds >= LOAN_DWELL_THRESHOLD:
            loan_rules.append("R4_LOAN_LONG_DWELL")
        if sig.gru_help_prob >= HELP_PROB_THRESHOLD:
            loan_rules.append("R5_GRU_HELP_PROB_HIGH")
        return {
            "action": ACTION_LOAN_COACH,
            "lock_submit_seconds": 0,
            "allow_llm_explanation": True,
            "matched_rules": loan_rules,
            "reason": "貸款試算頁偵測到長時間停留或高求助機率，主動提供白話教練引導",
            "user_segment": sig.user_segment,
        }

    # ===== 未命中：不介入（AI 不越權，交易仍由使用者顯式確認）=====
    return {
        "action": ACTION_NONE,
        "lock_submit_seconds": 0,
        "allow_llm_explanation": False,
        "matched_rules": [],
        "reason": "未命中任何介入規則，維持一般操作",
        "user_segment": sig.user_segment,
    }
