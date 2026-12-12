# -*- coding: utf-8 -*-
"""貸款教練（企劃書模組 3）：本息試算、防代辦話術、信用養成。

* :func:`equal_installment` 等額本息：每月固定還款額。
* :func:`equal_principal` 等額本金：每月固定本金、利息遞減。
* :func:`detect_agency_scam` 防代辦話術偵測（對應企劃書「防代辦話術」）。
* :func:`assess_eligibility` 模擬初審，不足時轉「信用養成」替代方案卡。

所有金額計算皆為純函式，輸入非法（0、負數、非整數期數）明確拋錯，
對應企劃書第 10 頁邊界測試要求。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

# 防代辦 / 詐騙話術規則。
# 每筆為 (匹配模式, 匹配方式, 展示標籤, 正確處置, 風險等級)：
#   匹配方式 "substr" 為一般子字串；"regex" 為正則（可容許被金額/單位打斷）。
AGENCY_RULES: List[Tuple[str, str, str, str, str]] = [
    ("代辦", "substr", "代辦", "合法貸款須由本人透過銀行官方管道申請，代辦可能涉及偽造文件或詐騙。", "MEDIUM"),
    ("包過", "substr", "包過", "「保證通過」「包過」是典型詐騙話術，任何銀行都不能保證核貸。", "HIGH"),
    ("包下款", "substr", "包下款", "「保證放款」常伴隨預繳手續費詐騙，請勿付款。", "HIGH"),
    ("內部渠道", "substr", "內部渠道", "所謂「內部渠道」「內部管道」多為詐騙，請透過官方客服查證。", "HIGH"),
    ("代接電話", "substr", "代接電話", "貸款審核電話應由本人親自接聽，代接可能涉及個資與詐騙風險。", "HIGH"),
    ("代接驗證碼", "substr", "代接驗證碼", "簡訊驗證碼等同身分憑證，絕不可交給他人或代接。", "HIGH"),
    # 容許「先繳 3000 元手續費」這類被金額/單位打斷的寫法（中間 0–8 個字元）
    (r"先繳.{0,8}?手續費", "regex", "先繳手續費", "放款前要求先繳手續費、保證金，是常見貸款詐騙特徵。", "HIGH"),
    ("刷信用", "substr", "刷信用", "「付費刷信用」「洗白徵信」為違法或詐騙行為，信用紀錄只能靠良好還款累積。", "HIGH"),
    ("洗白", "substr", "洗白", "「洗白信用」「洗白徵信」為違法或詐騙行為。", "HIGH"),
    ("驗證碼", "substr", "驗證碼", "請勿向任何人透露簡訊驗證碼或網銀密碼。", "MEDIUM"),
]


def _validate_loan_inputs(principal: Any, annual_rate: Any, months: Any) -> Tuple[float, float, int]:
    if principal is None or float(principal) <= 0:
        raise ValueError("貸款本金必須大於 0")
    if annual_rate is None or float(annual_rate) < 0:
        raise ValueError("年利率不可為負數")
    if months is None:
        raise ValueError("期數必須為正整數")
    try:
        months_f = float(months)
    except (TypeError, ValueError):
        raise ValueError("期數必須為正整數")
    if not months_f.is_integer() or months_f <= 0:
        raise ValueError("期數必須為正整數")
    return float(principal), float(annual_rate), int(months_f)


def _round2(x: float) -> float:
    return round(x + 1e-9, 2)


def equal_installment(principal: Any, annual_rate: Any, months: Any) -> Dict[str, Any]:
    """等額本息試算。

    月利率 r = 年利率 / 12 / 100；月供 = P·r·(1+r)^n / ((1+r)^n − 1)。
    年利率為 0 時月供 = P / n（避免除零）。
    """
    p, rate_year, n = _validate_loan_inputs(principal, annual_rate, months)
    r = rate_year / 100.0 / 12.0

    if r == 0:
        monthly_payment = p / n
        total_interest = 0.0
    else:
        factor = (1.0 + r) ** n
        monthly_payment = p * r * factor / (factor - 1.0)
        total_interest = monthly_payment * n - p

    # 攤還明細（只保留前 3 期做預覽，避免回應過大）
    schedule: List[Dict[str, Any]] = []
    remaining = p
    for k in range(1, n + 1):
        interest = remaining * r
        principal_part = monthly_payment - interest
        remaining = max(0.0, remaining - principal_part)
        schedule.append(
            {
                "month": k,
                "principal": _round2(principal_part),
                "interest": _round2(interest),
                "payment": _round2(monthly_payment),
                "remaining": _round2(remaining),
            }
        )

    return {
        "method": "EQUAL_INSTALLMENT",
        "method_label": "等額本息",
        "principal": _round2(p),
        "annual_rate": rate_year,
        "months": n,
        "monthly_payment": _round2(monthly_payment),
        "total_payment": _round2(monthly_payment * n),
        "total_interest": _round2(total_interest),
        "schedule_preview": schedule[:3],
        "last_payment": schedule[-1]["payment"],
        "note": "每月還款金額固定，前期利息占比高；實際利率與費用以銀行核定為準。",
    }


def equal_principal(principal: Any, annual_rate: Any, months: Any) -> Dict[str, Any]:
    """等額本金試算：每月固定償還本金 P/n，利息按剩餘本金計算，逐月遞減。"""
    p, rate_year, n = _validate_loan_inputs(principal, annual_rate, months)
    r = rate_year / 100.0 / 12.0
    monthly_principal = p / n

    schedule: List[Dict[str, Any]] = []
    remaining = p
    total_interest = 0.0
    for k in range(1, n + 1):
        interest = remaining * r
        payment = monthly_principal + interest
        total_interest += interest
        remaining = max(0.0, remaining - monthly_principal)
        schedule.append(
            {
                "month": k,
                "principal": _round2(monthly_principal),
                "interest": _round2(interest),
                "payment": _round2(payment),
                "remaining": _round2(remaining),
            }
        )

    return {
        "method": "EQUAL_PRINCIPAL",
        "method_label": "等額本金",
        "principal": _round2(p),
        "annual_rate": rate_year,
        "months": n,
        "monthly_principal": _round2(monthly_principal),
        "first_month_payment": schedule[0]["payment"],
        "last_month_payment": schedule[-1]["payment"],
        "total_payment": _round2(p + total_interest),
        "total_interest": _round2(total_interest),
        "schedule_preview": schedule[:3],
        "note": "每月本金固定、利息遞減，首月還款最高、之後逐月降低，總利息通常較少。",
    }


def calculate_loan(
    principal: Any, annual_rate: Any, months: Any, method: str = "EQUAL_INSTALLMENT"
) -> Dict[str, Any]:
    """統一入口，依 method 分派。"""
    method = (method or "EQUAL_INSTALLMENT").upper()
    if method == "EQUAL_PRINCIPAL":
        return equal_principal(principal, annual_rate, months)
    if method == "EQUAL_INSTALLMENT":
        return equal_installment(principal, annual_rate, months)
    raise ValueError(f"未知還款方式：{method}（僅支援 EQUAL_INSTALLMENT / EQUAL_PRINCIPAL）")


def detect_agency_scam(text: str) -> Dict[str, Any]:
    """偵測貸款代辦 / 詐騙話術，回傳命中關鍵字、等級與正確處置。"""
    text = text or ""
    hits: List[Dict[str, str]] = []
    is_high = False

    for pattern, kind, label, advice, level in AGENCY_RULES:
        matched = bool(re.search(pattern, text)) if kind == "regex" else (pattern in text)
        if matched:
            hits.append({"keyword": label, "advice": advice, "level": level})
            if level == "HIGH":
                is_high = True

    if not hits:
        return {
            "is_suspicious": False,
            "level": "LOW",
            "level_label": "未發現明顯風險話術",
            "hits": [],
            "correct_action": "仍請勿向他人透露驗證碼、帳密或簽署空白文件。",
        }

    return {
        "is_suspicious": True,
        "level": "HIGH" if is_high else "MEDIUM",
        "level_label": "高風險代辦/詐騙話術" if is_high else "可疑代辦話術",
        "hits": hits,
        "correct_action": (
            "貸款應由本人透過銀行官方管道申請；若對方要求代辦、代接審核電話、"
            "提供簡訊驗證碼或預繳手續費，請立即停止操作，並撥打 165 反詐騙專線或"
            "聯繫銀行官方客服查證。"
        ),
    }


def assess_eligibility(
    *,
    income_monthly: Any = None,
    credit_score: Any = None,
    debt_ratio: Any = None,
    overdue_months: Any = 0,
) -> Dict[str, Any]:
    """模擬初審（非真實徵信）。條件不足時回傳「信用養成」替代方案卡。

    模擬門檻（僅供教學原型，可在 README 調整）：
    信用分數 ≥ 700、月負債比 ≤ 40%、無逾期、有穩定收入。
    """
    reasons: List[str] = []

    try:
        income = float(income_monthly) if income_monthly not in (None, "") else None
    except (TypeError, ValueError):
        income = None
    try:
        score = float(credit_score) if credit_score not in (None, "") else None
    except (TypeError, ValueError):
        score = None
    try:
        ratio = float(debt_ratio) if debt_ratio not in (None, "") else None
    except (TypeError, ValueError):
        ratio = None
    try:
        overdue = int(float(overdue_months or 0))
    except (TypeError, ValueError):
        overdue = 0

    if income is None or income <= 0:
        reasons.append("未提供穩定月收入（模擬初審需有還款來源）")
    if score is None or score < 700:
        reasons.append("信用分數未達 700（模擬門檻），建議先養成信用紀錄")
    if ratio is None or ratio > 0.40:
        reasons.append("月負債比超過 40%，建議先降低負債")
    if overdue > 0:
        reasons.append(f"近 {overdue} 個月有逾期紀錄，需先恢復正常還款")

    if not reasons:
        return {
            "eligible": True,
            "level": "READY",
            "level_label": "符合模擬初審條件",
            "reasons": ["符合模擬初審條件，可進一步試算並透過官方管道申請"],
            "coaching": [],
        }

    return {
        "eligible": False,
        "level": "BUILD_CREDIT",
        "level_label": "建議先進行信用養成",
        "reasons": reasons,
        "coaching": [
            {"step": 1, "title": "按時還款", "detail": "設定自動扣款或繳款提醒，維持零逾期紀錄。"},
            {"step": 2, "title": "降低負債比", "detail": "優先償還循環信用與高利率卡債，把月負債比壓到 40% 以下。"},
            {"step": 3, "title": "建立信用紀錄", "detail": "若信用空白，可從一張信用卡或小額貸款開始，按時還款累積紀錄。"},
            {"step": 4, "title": "定期檢視信用報告", "detail": "每年可免費查閱信用報告，確認資料正確、無異常帳戶。"},
        ],
    }
