# -*- coding: utf-8 -*-
"""受控 LLM 說明層（LAYER 03）：參數注入白話說明，禁止編造利率。

設計原則（對應企劃書第 6 頁「受控 LLM + RAG：參數注入白話說明，禁止編造利率」）：

1. **預設零外部依賴**：未設定 API 金鑰時，使用模板生成白話說明，
   所有數字皆來自試算結果（參數注入），不會自行產生利率。
2. **可選接 LLM**：設定環境變數後，可呼叫任何 OpenAI 相容的
   ``/chat/completions`` 端點（OpenAI、Groq、本地 Ollama 相容端點等）。
3. **利率守門（guard）**：模型輸出若出現「輸入年利率以外的百分比數字」，
   視為疑似編造，捨棄模型輸出並回退模板，同時寫入稽核日誌。
4. **RAG 上下文**：以 :mod:`tricore.rag` 檢索的知識條目作為上下文注入。
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from . import rag
from .audit import AuditLogger

SYSTEM_PROMPT = (
    "你是 TriCore 金融教練的白話說明模組。只能使用使用者提供的「已計算結果」"
    "與「知識庫條目」作答；禁止新增、猜測或改變任何利率、費用或數字；"
    "禁止承諾貸款通過或保證獲利；不得提供具體投資建議。"
    "請用繁體中文、3 句以內、淺顯易懂，並在結尾提醒「實際利率與費用以銀行核定為準」。"
)

_PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")


def template_explain_loan(calc: Dict[str, Any]) -> str:
    """純模板白話說明（永遠可用，數字全部來自 calc）。"""
    principal = f"{calc['principal']:,.0f}"
    rate = f"{calc['annual_rate']:.2f}"
    months = calc["months"]
    if calc["method"] == "EQUAL_INSTALLMENT":
        return (
            f"以本金 {principal} 元、年利率 {rate}%、{months} 期試算，"
            f"等額本息每月固定還 {calc['monthly_payment']:,.0f} 元，"
            f"總利息 {calc['total_interest']:,.0f} 元、總還款 {calc['total_payment']:,.0f} 元。"
            "實際利率與費用以銀行核定為準。"
        )
    return (
        f"以本金 {principal} 元、年利率 {rate}%、{months} 期試算，"
        f"等額本金每月固定償還本金 {calc['monthly_principal']:,.0f} 元，"
        f"首月還 {calc['first_month_payment']:,.0f} 元、之後逐月遞減，"
        f"總利息 {calc['total_interest']:,.0f} 元、總還款 {calc['total_payment']:,.0f} 元。"
        "實際利率與費用以銀行核定為準。"
    )


def extract_percentages(text: str) -> List[float]:
    return [float(x) for x in _PERCENT_RE.findall(text or "")]


def rate_guard(text: str, allowed_rates: List[float]) -> tuple[bool, List[float]]:
    """檢查輸出中的百分比是否都在允許的利率集合內。

    回傳 ``(是否通過, 疑似編造的百分比清單)``。
    """
    allowed = {round(float(r), 6) for r in allowed_rates}
    bad = [p for p in extract_percentages(text) if round(p, 6) not in allowed]
    return (len(bad) == 0, sorted(set(bad)))


def _call_openai_compatible(base_url: str, api_key: str, model: str, payload: Dict[str, Any]) -> str:
    url = base_url.rstrip("/") + "/chat/completions"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"].strip()


def explain_loan(
    calc: Dict[str, Any],
    query: str = "",
    *,
    audit: Optional[AuditLogger] = None,
) -> Dict[str, Any]:
    """產出貸款白話說明，回傳來源（template / llm / 守門回退）與文字。"""
    context = rag.retrieve(query or "貸款 本息 試算 利率", top_k=2)
    template_text = template_explain_loan(calc)
    rag_ids = [c["id"] for c in context]

    base_url = os.environ.get("TRICORE_LLM_BASE_URL", "").strip()
    api_key = os.environ.get("TRICORE_LLM_API_KEY", "").strip()
    model = os.environ.get("TRICORE_LLM_MODEL", "gpt-4o-mini").strip()

    if not (base_url and api_key):
        return {
            "source": "template",
            "llm_used": False,
            "text": template_text,
            "rag": rag_ids,
            "note": "未設定 TRICORE_LLM_BASE_URL / TRICORE_LLM_API_KEY，使用離線模板說明。",
        }

    user_content = json.dumps(
        {"calc_result": calc, "knowledge": [c["content"] for c in context]},
        ensure_ascii=False,
    )
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        "temperature": 0.2,
    }

    try:
        text = _call_openai_compatible(base_url, api_key, model, payload)
    except (urllib.error.URLError, KeyError, json.JSONDecodeError, TimeoutError, OSError) as exc:
        if audit:
            audit.log("LLM_ERROR_FALLBACK", {"error_type": type(exc).__name__, "error": str(exc)[:200]})
        return {
            "source": "template_after_error",
            "llm_used": False,
            "text": template_text,
            "rag": rag_ids,
            "error": type(exc).__name__,
        }

    ok, bad_rates = rate_guard(text, [calc.get("annual_rate", 0.0)])
    if not ok:
        if audit:
            audit.log("LLM_GUARD_FALLBACK", {"bad_rates": bad_rates, "model": model})
        return {
            "source": "template_after_guard",
            "llm_used": True,
            "guard_fallback": True,
            "bad_rates": bad_rates,
            "text": template_text,
            "rag": rag_ids,
        }

    if audit:
        audit.log("LLM_EXPLAIN_OK", {"model": model, "rag": rag_ids})
    return {"source": "llm", "llm_used": True, "text": text, "rag": rag_ids}
