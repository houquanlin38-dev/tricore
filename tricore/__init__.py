# -*- coding: utf-8 -*-
"""TriCore · AI 金融教練原型套件。

對應《AI 金融教練「TriCore」專案企劃書》：
- engine   行為觸發引擎（規則優先、確定性兜底，企劃書第 7 頁核心演算法）
- risk     支付防詐風險評分表
- savings  儲蓄任務鏈狀態機與分眾設定檔
- loan     貸款教練：本息試算、防代辦話術、信用養成
- rag      離線輕量知識檢索（受控 LLM 的 RAG 上下文）
- llm      受控 LLM 說明層（預設模板，可選 OpenAI 相容端點）
- audit    LAYER 04 稽核日誌（JSONL）
- server   零第三方依賴的 HTTP API + 靜態前端託管
"""

__version__ = "1.0.0"
__all__ = [
    "models",
    "engine",
    "risk",
    "savings",
    "loan",
    "rag",
    "llm",
    "audit",
    "server",
    "cli",
]
