# 半導體產業 ESG 指標萃取系統

> **淡江大學資訊管理學系｜系統分析與設計（C 班）第一組 期末專題**  
> 組員（貢獻度各 25%）：林宥良 (414637024) · 楊秉育 (414637230) · 蔡承澤 (414637321) · 廖翊宸 (414637297)

## 1. 系統簡介與五層架構（5-Layer DAG）

本系統自動解析台灣半導體企業中／英文 ESG 永續報告書 PDF，萃取**範疇一+二溫室氣體排放量**與**製程用水回收率**，並透過防幻覺驗證、演算法工程師人工補正與指導教授隨機抽驗機制確保數據可信度。

程式碼嚴格依物件導向五層架構拆分，維持單向無循環相依（DAG）：

```text
presentation/  (Layer 1: HCI)               ──«use»──▶ domain/, foundation/
domain/        (Layer 2: Problem Domain)    ──«use»──▶ data_access/, external/, foundation/
data_access/   (Layer 3: Data Management)   ──«use»──▶ foundation/
external/      (Layer 4: Physical Arch)     ──«use»──▶ foundation/
foundation/    (Layer 5: Foundation)        ──▶ (零向上相依)
```

- **資料庫核心實體（7 張核心表 + 操作稽核表）**：`companies`、`esg_reports`、`esg_indicators`、`extraction_rules`、`annotation_tasks`、`audit_records`、`users`、`operation_logs`（SQLite / MySQL 8.4 雙相容）。
- **章程 A7 / A8 備援與資安**：
  - 僅記錄去識別化操作代碼（`STU-01` / `RES-01` / `ENG-01` / `SUP-01`），不存個資。
  - PDF 加密時可切換「公開網頁純文字備援」流程；API 額度監控達門檻自動警示並支援降級模擬。

---

## 2. 開箱即用預設測試帳號

首次啟動系統會自動冪等預載 4 組測試帳號、預設萃取規則清冊與 **20 家台灣半導體企業示範資料**（含 30 筆抽驗基準紀錄）：

| 角色 | 帳號 | 密碼 | 去識別化代碼 | 權限範圍 |
|---|---|---|---|---|
| 🎓 學生 | `student` | `esg2026` | `STU-01` | 查詢、上傳解析、指標比較、下載 (`ESG-01`~`04`, `06`) |
| 🔬 研究人員 | `researcher` | `esg2026` | `RES-01` | 進階查詢、上傳解析、指標比較、下載 (`ESG-01`~`04`, `06`) |
| 🛠️ 演算法工程師 | `engineer` | `esg2026` | `ENG-01` | 標註補正任務、萃取規則清冊管理 (`ESG-05`) |
| 🔎 指導教授／管理者 | `supervisor` | `esg2026` | `SUP-01` | G2 達標儀表板、隨機抽驗、操作稽核日誌 (`ESG-07`) |

---

## 3. 快速啟動

### A. 本機開發（SQLite）

```powershell
pip install -r requirements.txt
Copy-Item .env.example .env   # 填入 GEMINI_API_KEY
python -m streamlit run app.py --server.port=3000
```

另開終端機可啟動後端 `/api` 服務：
```powershell
python api_server.py          # http://127.0.0.1:8000/api/health
```

### B. 系上 Docker Lab（S14 容器）部署

1. 連上實驗室 WireGuard VPN，透過 SSH 登入 S14 容器後將專案放置於 `/workspace`。
2. 將 `.env`（含 `GEMINI_API_KEY`）與系上提供的 `database.env` 放於 `/workspace`（兩者皆已受 `.gitignore` 保護，**嚴禁上傳 GitHub**）。
3. 執行一鍵啟動腳本：
   ```bash
   chmod +x /workspace/start_lab.sh
   /workspace/start_lab.sh
   ```
4. 驗證監聽埠號：`ss -lntp | grep -E ':(3000|8000)\b'`，即可從 `https://s14.lab.internal/` 與 `https://s14.lab.internal/api/health` 存取。

---

## 4. 自動化測試

```powershell
python -m unittest discover -s tests -v
```
