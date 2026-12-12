# -*- coding: utf-8 -*-
"""離線輕量 RAG 知識檢索（LAYER 03）。

不依賴外部向量庫或網路，以關鍵字加權評分檢索內建金融知識條目，
作為受控 LLM 的上下文；即使未設定 LLM，也能直接做為白話說明來源。
"""
from __future__ import annotations

from typing import Any, Dict, List

KNOWLEDGE: List[Dict[str, Any]] = [
    {
        "id": "equal_installment",
        "title": "什麼是等額本息？",
        "keywords": ["等額本息", "本息", "月供", "每月還款", "固定"],
        "content": (
            "等額本息是每月還款金額固定的還款方式，前期利息占比高、本金占比低，"
            "適合希望每月支出穩定的人。"
        ),
    },
    {
        "id": "equal_principal",
        "title": "什麼是等額本金？",
        "keywords": ["等額本金", "本金", "遞減", "首月", "利息"],
        "content": (
            "等額本金每月償還固定本金，利息隨剩餘本金遞減，因此首月還款最高、"
            "之後逐月降低，總利息支出通常較少。"
        ),
    },
    {
        "id": "cooling_off",
        "title": "什麼是轉帳冷卻期？",
        "keywords": ["冷卻", "阻斷", "確認", "轉帳", "防詐", "詐騙", "二次確認"],
        "content": (
            "高風險轉帳會先進入冷卻緩衝，要求使用者完成交易目的釐清與二次確認，"
            "期間無法送出，以降低遭詐騙或誤轉的機率。"
        ),
    },
    {
        "id": "agency_scam",
        "title": "貸款代辦與驗證碼風險",
        "keywords": ["代辦", "代接", "驗證碼", "手續費", "詐騙", "包過", "保證放款"],
        "content": (
            "合法貸款不會要求代辦、代接審核電話、提供簡訊驗證碼或預繳手續費；"
            "遇到這類要求應停止操作，並向銀行或 165 反詐騙專線查證。"
        ),
    },
    {
        "id": "credit_build",
        "title": "如何養成信用？",
        "keywords": ["信用", "養成", "負債比", "逾期", "信用報告", "還款"],
        "content": (
            "按時還款、降低負債比、建立穩定信用紀錄並定期檢視信用報告，"
            "是提升信用評等的四個關鍵步驟。"
        ),
    },
    {
        "id": "segment_design",
        "title": "分眾介面設計",
        "keywords": ["青年", "熟齡", "分眾", "大字", "無障礙", "模式"],
        "content": (
            "青年模式強調任務解鎖與徽章回饋；熟齡模式放大字級、提高對比、"
            "增加扣款前提醒與更長的確認緩衝。"
        ),
    },
]


def retrieve(query: str, top_k: int = 2) -> List[Dict[str, Any]]:
    """依關鍵字命中數加權檢索，回傳最相關的前 top_k 筆知識。"""
    q = (query or "").lower()
    scored: List[tuple[int, Dict[str, Any]]] = []
    for item in KNOWLEDGE:
        score = 0
        for kw in item["keywords"]:
            if kw.lower() in q:
                score += 1
        if score > 0:
            scored.append((score, item))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
    return [item for _, item in scored[:top_k]]
