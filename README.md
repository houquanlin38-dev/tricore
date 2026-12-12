# TriCore · AI 金融教練

[![CI](https://github.com/your-github-username/tricore/actions/workflows/ci.yml/badge.svg)](https://github.com/your-github-username/tricore/actions/workflows/ci.yml)
[![Pages](https://github.com/your-github-username/tricore/actions/workflows/pages.yml/badge.svg)](https://github.com/your-github-username/tricore/pages)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> 以**行為觸發、互動閉環與防詐內嵌**重構數位金融體驗
> CODING 101 (2027) · 第 21 組專案企劃落地原型
> 團隊：林厚全、王宇承、肖天培、招俊傑

---

## 這是什麼

TriCore 是《AI 金融教練「TriCore」專案企劃書》的**可執行原型**，把企劃書中的三大功能模組、四層系統架構與核心決策演算法，落地成一個**零第三方依賴、可直接推上 GitHub 並在 GitHub Pages 演示**的完整專案：

- **後端**：Python 3.10+ 標準函式庫實作的 REST API（`http.server`），含規則引擎、風險評分、狀態機、本息試算、稽核日誌。
- **前端**：原生 HTML / CSS / JavaScript 單頁應用，**內建一份與後端逐條對齊的 JS 規則引擎**，因此純靜態部署到 GitHub Pages 也能完整運作。
- **測試**：82 個單元測試，覆蓋企劃書第 10 頁要求的 `0`、負數、`30,000` 臨界值、缺漏欄位等邊界。
- **工程化**：JSON Schema 契約、GitHub Actions（CI 測試 + Pages 部署）、`main/develop` 分支規範、PR 與 DoD、AI 程式碼審查四步。

> 所有資料皆為模擬，**不連接真實交易、不儲存真實個資、不構成金融建議**。

---

## 功能與企劃書對應

| 企劃書內容 | 本專案實作 |
|---|---|
| 模組 1：儲蓄任務鏈（青年徽章 / 熟齡大字提醒） | `tricore/savings.py` 任務狀態機 + 分眾設定檔；前端分頁 1 |
| 模組 2：支付防詐內嵌（異常偵測、目的釐清、延遲確認） | `tricore/engine.py` + `risk.py` + `server.py` 確認閘門；前端分頁 2 + 冷卻阻斷彈窗 |
| 模組 3：貸款教練（試算、防代辦、信用養成） | `tricore/loan.py` + `llm.py` + `rag.py`；前端分頁 3 |
| LAYER 01 前端互動層 | `web/`（分眾渲染、微行為採集、事件流） |
| LAYER 02 觸發與風控閘門 | `engine.py` 確定性規則優先 + GRU 機率欄位（模擬） |
| LAYER 03 受控 LLM + RAG | `llm.py`（模板預設 / 可選 OpenAI 相容端點 + 利率守門）、`rag.py`（離線知識檢索） |
| LAYER 04 模擬資料與稽核 | `audit.py` 寫入 `logs/audit.jsonl`，前端稽核分頁 |
| 第 7 頁核心演算法 `decide_intervention` | 逐行對齊，見下方[核心規則](#核心決策規則企劃書第-7-頁) |
| 第 8 頁 JSON Schema 契約先行 | `schemas/*.schema.json` |
| 第 8 頁 Git 分支 / PR / DoD | `CONTRIBUTING.md` + `.github/workflows/ci.yml` |
| 第 10 頁 AI 產出治理四步 | `CONTRIBUTING.md` 第 6 節 |

---

## 快速開始

### 方式一：GitHub Pages（免安裝，推上去就能線上演示）

本倉庫已內建 `.github/workflows/pages.yml`，推送到 `main` 後會自動把 `web/` 部署成靜態網站。前端在沒有後端時會自動使用內建 JS 規則引擎，三大模組皆可完整操作。

### 方式二：本機命令列演示（零依賴，最快看到成果）

需要 Python 3.10+（無需 `pip install` 任何套件）：

```bash
python -m tricore.cli demo
```

會依序展示：青年/熟齡高風險轉帳決策、GRU 模型兜底、貸款猶豫辨識、儲蓄任務狀態機、等額本息/本金試算、防代辦話術、信用養成與稽核日誌。

單筆決策：

```bash
python -m tricore.cli decide --json "{\"screen\":\"TRANSFER\",\"user_segment\":\"YOUTH\",\"is_new_payee\":true,\"transfer_amount\":30000,\"amount_edits\":3}"
```

### 方式三：本機網頁版（前後端分離，推薦用於展示）

```bash
python -m tricore.server
# 瀏覽器開啟 http://127.0.0.1:8000
```

- 前端會自動偵測後端：連線成功時右上角顯示「已連接後端 API」，稽核寫入 `logs/audit.jsonl`。
- 後端未啟動時，前端自動改用內建規則引擎（等同 GitHub Pages 模式）。
- 可加參數：`python -m tricore.server --host 0.0.0.0 --port 8000`。

### 執行測試

```bash
python -m unittest discover -s tests -v
```

預期輸出：`Ran 82 tests ... OK`。

---

## 目錄結構

```text
tricore/
├── .github/workflows/
│   ├── ci.yml                  # 推播/PR 自動跑 3.10–3.13 測試、Schema 與 JS 語法檢查
│   └── pages.yml               # 自動部署 web/ 到 GitHub Pages
├── schemas/                    # 介面契約（JSON Schema，契約先行）
│   ├── behavior_signal.schema.json
│   ├── decision.schema.json
│   ├── transfer_risk.schema.json
│   └── loan_calc.schema.json
├── tricore/                    # Python 後端套件（零第三方依賴）
│   ├── models.py               # BehaviorSignal 資料模型與輸入驗證
│   ├── engine.py               # 行為觸發引擎（企劃書第 7 頁核心演算法）
│   ├── risk.py                 # 支付防詐風險評分表
│   ├── savings.py              # 儲蓄任務狀態機 + 分眾設定檔
│   ├── loan.py                 # 本息試算、防代辦話術、信用養成
│   ├── rag.py                  # 離線輕量 RAG 知識檢索
│   ├── llm.py                  # 受控 LLM 說明層（模板 + 利率守門）
│   ├── audit.py                # LAYER 04 JSONL 稽核日誌
│   ├── server.py               # 標準庫 HTTP API + 靜態託管
│   └── cli.py                  # 命令列演示劇本
├── web/                        # 前端（可直接部署 GitHub Pages）
│   ├── index.html
│   ├── styles.css
│   └── app.js                  # 內建 JS 規則引擎（與 Python 對齊）+ API 優先/離線回退
├── tests/                      # 82 個單元/整合測試
├── examples/demo_signals.json # 示範行為訊號
├── docs/architecture.md        # 四層架構與設計說明
├── logs/                       # 執行期稽核日誌（git 忽略 *.jsonl）
├── CONTRIBUTING.md              # 分支規範、DoD、AI 審查四步
├── requirements.txt            # 零依賴說明（含可選 LLM 環境變數）
├── pyproject.toml
├── .gitignore
├── LICENSE
└── README.md
```

---

## API 一覽

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/api/health` | 健康檢查與四層標示 |
| POST | `/api/decide` | 行為訊號 → 觸發決策（`SCAM_GUARD_INTERVENE` / `LOAN_COACH` / `NONE`） |
| POST | `/api/transfer/score` | 轉帳風險評分表（分數、等級、命中明細、硬規則決策） |
| POST | `/api/transfer/confirm` | 冷卻後二次確認閘門（校驗冷卻、勾選、目的釐清） |
| POST | `/api/savings/create` `/start` `/deposit` | 儲蓄任務建立、啟用、存款推進狀態機 |
| POST | `/api/loan/calc` | 等額本息 / 等額本金試算 |
| POST | `/api/loan/agency-check` | 防代辦話術偵測 |
| POST | `/api/loan/eligibility` | 模擬資格盤點與信用養成方案 |
| POST | `/api/loan/explain` | 受控白話說明（模板或 LLM，含利率守門） |
| GET | `/api/audit?n=50` | 最近稽核日誌 |

請求/回應欄位以 `schemas/` 下的 JSON Schema 為準。

---

## 核心決策規則（企劃書第 7 頁）

閾值集中定義在 `tricore/engine.py`，前端 `web/app.js` 同步：

| 規則 | 條件 | 動作 / 參數 |
|---|---|---|
| R1 | 轉帳畫面 + 新收款人 + 金額 `≥ 30,000` | 防詐介入 |
| R2 | 轉帳畫面 + 新收款人 + 金額修改 `≥ 3` 次 | 防詐介入 |
| R3 | GRU 詐騙機率 `≥ 0.75`（模型兜底，全域） | 防詐介入 |
| R4 | 貸款試算畫面 + 停留 `≥ 25` 秒 | 貸款教練 |
| R5 | 貸款試算畫面 + GRU 求助機率 `≥ 0.70` | 貸款教練 |
| 冷卻緩衝 | 青年 `3` 秒、熟齡 `5` 秒 | 高風險轉帳強制倒數 |

```python
def decide_intervention(sig: BehaviorSignal) -> dict:
    # 第一層：硬性高風險防詐規則優先（確定性兜底）
    high_risk = (
        sig.screen == "TRANSFER"
        and sig.is_new_payee
        and (sig.transfer_amount >= 30000 or sig.amount_edits >= 3)
    )
    if high_risk or sig.gru_scam_prob >= 0.75:
        return {
            "action": "SCAM_GUARD_INTERVENE",
            "lock_submit_seconds": 5 if sig.user_segment == "SENIOR" else 3,
            "allow_llm_explanation": True,
        }
    # 第二層：貸款試算猶豫辨識
    if sig.screen == "LOAN_CALC" and (
        sig.dwell_seconds >= 25 or sig.gru_help_prob >= 0.70
    ):
        return {"action": "LOAN_COACH", "lock_submit_seconds": 0,
                "allow_llm_explanation": True}
    return {"action": "NONE", "lock_submit_seconds": 0,
            "allow_llm_explanation": False}
```

> 設計原則：**AI 負責引導、系統掌握風控決策**；AI 只輸出建議，交易須由使用者顯式確認。

---

## 受控 LLM + RAG（可選）

預設使用離線模板生成白話說明，數字全部來自試算結果，**不會編造利率**。若要接入模型，設定環境變數即可（支援任何 OpenAI 相容端點，如 OpenAI、Groq、本地 Ollama 相容服務）：

```bash
# Windows PowerShell
$env:TRICORE_LLM_BASE_URL="https://api.openai.com/v1"
$env:TRICORE_LLM_API_KEY="sk-xxxx"
$env:TRICORE_LLM_MODEL="gpt-4o-mini"
python -m tricore.server
```

```bash
# macOS / Linux
export TRICORE_LLM_BASE_URL="https://api.openai.com/v1"
export TRICORE_LLM_API_KEY="sk-xxxx"
export TRICORE_LLM_MODEL="gpt-4o-mini"
python -m tricore.server
```

安全機制：系統提示詞禁止新增/猜測利率；輸出經 `rate_guard` 檢查，若出現輸入年利率以外的百分比，自動捨棄模型輸出、回退模板並寫入稽核（`LLM_GUARD_FALLBACK`）。**API Key 請勿寫入程式碼或提交到 Git**（`.gitignore` 已排除 `.env`）。

---

## 部署到 GitHub（三步）

### 1. 建立本地倉庫並提交

若本機尚未安裝 Git，請先至 <https://git-scm.com/downloads> 安裝（或使用 GitHub Desktop）。在本專案資料夾執行：

```bash
git init
git add .
git commit -m "feat: TriCore AI 金融教練原型（三大模組 + 四層架構 + 82 測試）"
git branch -M main
```

### 2. 建立 GitHub 遠端倉庫並推送

方式 A：用 GitHub CLI（<https://cli.github.com>）

```bash
gh repo create tricore --public --source=. --remote=origin --push
```

方式 B：在 GitHub 網頁新建空倉庫 `tricore` 後：

```bash
git remote add origin https://github.com/<你的使用者名稱>/tricore.git
git push -u origin main
```

### 3. 開啟 GitHub Pages

1. 進入倉庫 **Settings → Pages**。
2. **Build and deployment → Source** 選擇 **GitHub Actions**（本倉庫的 `pages.yml` 會自動部署 `web/`）。
3. 推送到 `main` 後，在 **Actions** 頁籤確認 `Deploy GitHub Pages` 成功，即可透過
   `https://<你的使用者名稱>.github.io/tricore/` 開啟線上演示。

> 若要讓 README 頂部的 CI / Pages 徽章正確顯示，請把徽章網址中的 `your-github-username` 換成你的 GitHub 使用者名稱。

### 協作分支規範

採 `main` / `develop` 雙主幹，功能分支 `feature/*` 須經同儕 Code Review 始可合併；完整 DoD、Commit 規範與 AI 程式碼審查四步見 [CONTRIBUTING.md](CONTRIBUTING.md)。

---

## 與企劃書頁碼對照

| 企劃書頁碼 | 內容 | 程式碼位置 |
|---|---|---|
| 第 2–3 頁 | 市場痛點、典範轉移（被動工具箱→情境感知協作者） | `web/index.html` 首頁文案、`docs/architecture.md` |
| 第 4 頁 | 系統運作流程（事件流→觸發引擎→三大模組→受控回應） | `web/app.js` 事件流、`server.py` 路由 |
| 第 5 頁 | 三大模組原型規格（狀態機/評分表/試算函式） | `savings.py`、`risk.py`、`loan.py` |
| 第 6 頁 | 四層系統架構 | `docs/architecture.md`、`tricore/` 分層 |
| 第 7 頁 | 核心演算法 `decide_intervention` | `engine.py`、`web/app.js` |
| 第 8 頁 | Kanban、Git/PR、JSON Schema 契約 | `CONTRIBUTING.md`、`schemas/`、`.github/workflows/ci.yml` |
| 第 9 頁 | 團隊分工與 AI 工具應用 | 本 README、`CONTRIBUTING.md` |
| 第 10 頁 | AI 產出治理四步、邊界測試 | `tests/`、`CONTRIBUTING.md` 第 6 節 |
| 第 11 頁 | 「AI 提供協助・客戶保有選擇・銀行掌握風控」 | 頁尾與確認閘門設計 |

---

## 免責聲明

本專案為 CODING 101 課程教學原型，所有金融數據、模型機率與風控門檻皆為**模擬與教學用途**，不代表任何真實銀行或金融機構之政策，亦不構成投資、貸款或轉帳建議。實際金融服務請以銀行官方規範與主管機關規定為準；如遇疑似詐騙，請撥打 **165 反詐騙專線**。

## License

[MIT](LICENSE) © 2026 TriCore Team (CODING 101 · Group 21)
