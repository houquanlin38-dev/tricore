# 貢獻指南（TriCore · CODING 101 第 21 組）

本專案依企劃書第 8 頁「Git 分支與 PR 審查、四階段看板與 DoD、介面契約先行」運作。

## 1. 分支規範（main / develop 雙主幹）

- `main`：隨時保持可部署、可演示，只接受來自 `develop` 的 PR（或緊急修補 `hotfix/*`）。
- `develop`：日常整合分支，功能完成並通過測試後合入。
- 功能分支命名：`feature/<模組>-<簡述>`，例如 `feature/transfer-cooldown`、`feature/savings-badge`。
- 修補分支：`fix/<問題>`；文件：`docs/<主題>`；重構：`refactor/<主題>`。

```bash
git checkout develop
git pull origin develop
git checkout -b feature/transfer-cooldown
# ...開發、提交...
git push -u origin feature/transfer-cooldown
# 到 GitHub 開 PR：feature/transfer-cooldown → develop，至少一位同儕 Code Review 後合併
```

## 2. Commit 訊息

建議使用 Conventional Commits：`feat:`、`fix:`、`test:`、`docs:`、`refactor:`、`chore:`。

```
feat(engine): 新增熟齡 5 秒冷卻緩衝
test(loan): 補上 30000 臨界與零利率案例
```

## 3. 介面契約先行

- 新增或修改 API 請先更新 `schemas/*.schema.json` 與 `docs/architecture.md`，再實作。
- 前後端共用同一套欄位名稱（`action`、`lock_submit_seconds`、`matched_rules` 等）。
- 若修改 `tricore/engine.py` 的規則，必須同步修改 `web/app.js` 的內建引擎，並補測試。

## 4. 完成定義（DoD）

一張卡片可移到「完成」前，需同時滿足：

1. 功能符合企劃書對應頁面的互動流程與分眾規格。
2. 新增/修改邏輯有對應單元測試，且 `python -m unittest discover -s tests -v` 全部通過。
3. `python -m compileall -q tricore tests` 與 `node --check web/app.js` 通過。
4. 邊界案例已實測：金額 `0`、負數、`30,000` 臨界值、缺漏欄位、機率 `0.75/0.70` 臨界。
5. 介面契約（JSON Schema）與 API 文件已更新。
6. 通過同儕 Code Review，PR 描述註記 AI 輔助範圍與驗證方式（見第 6 節）。

## 5. 本地開發指令

```bash
# 零依賴，Python 3.10+
python -m unittest discover -s tests -v   # 測試
python -m tricore.cli demo                 # 命令列完整演示
python -m tricore.server                  # 啟動網頁版 http://127.0.0.1:8000
```

## 6. AI 輔助程式碼審查四步（企劃書第 10 頁）

使用 Copilot / Cursor / ChatGPT 等工具產生程式碼後，合併前必須：

1. **靜態與安全檢視**：逐行核對金融計算與風控條件，杜絕幻覺套件與硬編碼（例如不得寫死未經驗證的利率）。
2. **動態執行與邊界測試**：實測金額 0、負數、30,000 臨界值、缺漏欄位輸入。
3. **重構與去冗餘**：簡化過度複雜的抽象層，統一團隊命名規範。
4. **採納與 PR 留痕**：通過驗證始得合併，PR 註記 AI 輔助範圍與驗證方式（哪些區塊由 AI 生成、以哪些測試驗證）。

## 7. 看板四階段

`待辦 To Do → 進行中 In Progress → 待審查 Review → 完成 Done`，每張卡片明訂測試通過與契約更新標準（DoD）。
