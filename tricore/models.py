# -*- coding: utf-8 -*-
"""行為訊號資料模型與輸入驗證（LAYER 02 契約）。

對應企劃書第 10 頁 AI 產出治理要求：實測「金額為 0、負數、30,000 臨界值
與缺漏欄位輸入」。所有進入決策引擎的資料都先經過 ``parse_signal``：

* 缺漏欄位：非嚴格模式補預設值並記錄 ``warnings``，不中斷請求；
  嚴格模式（``strict=True``，測試/批次用）直接拋錯。
* 非法數值（負數、機率超出 0~1、非數字）：一律拋 ``ValueError``。
"""
from __future__ import annotations

from dataclasses import dataclass, asdict, field
from typing import Any, Dict, List, Optional

# 分眾：青年 / 熟齡（企劃書第 2、5、6 頁）
VALID_SEGMENTS = ("YOUTH", "SENIOR")
# 觸發引擎關心的畫面
VALID_SCREENS = ("TRANSFER", "LOAN_CALC", "SAVINGS", "HOME", "OTHER")

# 各欄位的預設值（缺漏時補上）
_DEFAULTS: Dict[str, Any] = {
    "screen": "OTHER",
    "user_segment": "YOUTH",
    "is_new_payee": False,
    "transfer_amount": 0.0,
    "amount_edits": 0,
    "dwell_seconds": 0.0,
    "gru_scam_prob": 0.0,
    "gru_help_prob": 0.0,
    "session_id": "",
}


@dataclass
class BehaviorSignal:
    """使用者操作事件流中，單一筆用於觸發決策的行為訊號。"""

    screen: str = "OTHER"
    user_segment: str = "YOUTH"
    is_new_payee: bool = False
    transfer_amount: float = 0.0
    amount_edits: int = 0
    dwell_seconds: float = 0.0
    gru_scam_prob: float = 0.0
    gru_help_prob: float = 0.0
    session_id: str = ""
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _to_float(value: Any, name: str) -> tuple[float, bool]:
    """回傳 (數值, 是否缺漏)。無法轉換時拋 ValueError。"""
    if value is None or value == "":
        return 0.0, True
    try:
        return float(value), False
    except (TypeError, ValueError):
        raise ValueError(f"欄位 {name} 必須是數值，收到：{value!r}")


def _to_int(value: Any, name: str) -> tuple[int, bool]:
    if value is None or value == "":
        return 0, True
    try:
        f = float(value)
        if not f.is_integer():
            raise ValueError
        return int(f), False
    except (TypeError, ValueError):
        raise ValueError(f"欄位 {name} 必須是整數，收到：{value!r}")


def parse_signal(data: Optional[Dict[str, Any]], *, strict: bool = False) -> BehaviorSignal:
    """把 dict（來自 API JSON 或測試）解析成 ``BehaviorSignal``。

    :param data: 原始輸入；``None`` 視同空 dict。
    :param strict: 為 True 時，任何欄位缺漏都拋 ``ValueError``。
    :raises ValueError: 負數、非數字、機率超出區間、strict 下缺欄位。
    """
    data = data or {}
    warnings: List[str] = []

    screen = str(data.get("screen", _DEFAULTS["screen"]) or "OTHER").strip().upper()
    segment = str(data.get("user_segment", _DEFAULTS["user_segment"]) or "YOUTH").strip().upper()

    if screen not in VALID_SCREENS:
        warnings.append(f"未知 screen={screen!r}，已歸類為 OTHER")
        screen = "OTHER"
    if segment not in VALID_SEGMENTS:
        warnings.append(f"未知 user_segment={segment!r}，已預設為 YOUTH")
        segment = "YOUTH"

    amount, miss_amount = _to_float(data.get("transfer_amount"), "transfer_amount")
    edits, miss_edits = _to_int(data.get("amount_edits"), "amount_edits")
    dwell, miss_dwell = _to_float(data.get("dwell_seconds"), "dwell_seconds")
    scam_p, miss_scam = _to_float(data.get("gru_scam_prob"), "gru_scam_prob")
    help_p, miss_help = _to_float(data.get("gru_help_prob"), "gru_help_prob")

    missing: List[str] = []
    # screen / user_segment 為契約必要欄位（即使有預設值，仍記錄缺漏）
    if data.get("screen") in (None, ""):
        missing.append("screen")
    if data.get("user_segment") in (None, ""):
        missing.append("user_segment")
    for name, missed in (
        ("transfer_amount", miss_amount),
        ("amount_edits", miss_edits),
        ("dwell_seconds", miss_dwell),
        ("gru_scam_prob", miss_scam),
        ("gru_help_prob", miss_help),
    ):
        if missed:
            missing.append(name)

    if missing:
        warnings.append("缺漏欄位已套用預設值：" + ", ".join(missing))
        if strict:
            raise ValueError("缺漏必要欄位：" + ", ".join(missing))

    # ---- 非法值檢查（不論 strict 與否都拒絕）----
    if amount < 0:
        raise ValueError("transfer_amount 不可為負數")
    if edits < 0:
        raise ValueError("amount_edits 不可為負數")
    if dwell < 0:
        raise ValueError("dwell_seconds 不可為負數")
    for prob, name in ((scam_p, "gru_scam_prob"), (help_p, "gru_help_prob")):
        if not 0.0 <= prob <= 1.0:
            raise ValueError(f"{name} 必須介於 0 與 1 之間，收到 {prob}")

    is_new_payee = bool(data.get("is_new_payee", False))
    session_id = str(data.get("session_id", "") or "")

    return BehaviorSignal(
        screen=screen,
        user_segment=segment,
        is_new_payee=is_new_payee,
        transfer_amount=amount,
        amount_edits=edits,
        dwell_seconds=dwell,
        gru_scam_prob=scam_p,
        gru_help_prob=help_p,
        session_id=session_id,
        warnings=warnings,
    )
