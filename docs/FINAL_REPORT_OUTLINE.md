# 期末 SA 專題報告編排骨架（嚴格對齊系上畢專目錄與期末注意事項）

> **繳交截止時間**：`2027/01/06（三）12:00`  
> **繳交檔名**：`第一組_半導體產業ESG指標萃取系統_期末報告.pdf`  
> **成績比重**：專題文件 50% ＋ 操作展示影片 50%  
> **最新交接素材包與錄影腳本**：請優先參閱 [TEAM_HANDOFF.md](file:///c:/yoyo/NLP/Project2/docs/TEAM_HANDOFF.md)

---

## 第一頁（封面／摘要頁）四項必備檢核表

1. **組員名單與詳細分工表（須具體列出負責項目與貢獻度）**
   - 林宥良（414637024）：PM／系統分析、需求彙整與文件統整（25%）
   - 廖翊宸（414637297）：前端介面（`presentation/`）、視覺化比較與使用者測試（25%）
   - 蔡承澤（414637321）：後端五層架構、`data_access/` 7 表資料庫與 S14 Docker 部署（25%）
   - 楊秉育（414637230）：演算法萃取、防幻覺驗證規則與單元測試協調（25%）
2. **系統實機操作展示影片 URL**
   - `https://youtu.be/<請填入不公開影片連結>`（長度 **≤ 12 分鐘**，嚴禁僅用 PPT 錄音）
3. **GitHub 儲存庫 URL**
   - `https://github.com/yulaing530-hue/Project-esg_extractor`
   - [ ] 若為 Private，已於 Settings → Collaborators 加入 **`cpyoue`**
   - [ ] 已確認未上傳 `.env`、`database.env`、`wireguard.conf`、`id_ed25519`
4. **可執行系統公開入口 URL 與預設測試帳號（嚴禁填 `localhost`）**
   - 公開系統網址：`https://esg-extractor-tku.web.app`（API：`https://esg-extractor-tku.web.app/api/health`）
   - 登入頁支援 **Google 登入**、**訪客體驗**，以及 **連點左上角 Logo 8 下** 開啟測試帳號面板：
   - 學生測試帳號：`student` / `esg2026`（`STU-01`）
   - 研究人員帳號：`researcher` / `esg2026`（`RES-01`）
   - 演算法工程師：`engineer` / `esg2026`（`ENG-01`）
   - 指導教授／管理：`supervisor` / `esg2026`（`SUP-01`）

---

## 畢業專題文件標準目錄（未依此格式編排不予計分）

### 壹、緒論（對應 System Request）
- 1.1 研究背景與動機（Business Need：半導體永續報告書格式不一、人工核對耗時）
- 1.2 專題目的及重要性（Business Requirements：自動萃取、原文佐證、跨企業比較）
- 1.3 主要研究問題與目標（專案章程 G1、G2、G3 量化門檻）
- 1.4 系統功能簡介與預期效益（Business Value）
- 1.5 系統使用對象與範圍界定（4 類角色＋納入／不納入範圍）

### 貳、相關技術應用與重要文獻
- 2.1 相關技術應用（PyMuPDF 文字解析、LLM 結構化 JSON 萃取、五層架構設計）
- 2.2 系統需求分析（Functional Requirements `ESG-01`~`ESG-07` 與 Non-Functional Requirements：PBKDF2 認證、去識別化代碼、A7/A8 備援）
- 2.3 市場相關商品或工具優缺點比較表

### 參、系統概要設計（對應 `docs/SA_DIAGRAMS.md`）
- 3.1 工具和技術選擇
- 3.2 系統架構圖（5-Layer Package Diagram + 6 條 DAG 相依說明）
- 3.3 使用案例圖（Use Case Diagram）
- 3.4 活動圖（Activity Diagram — 含 PDF 加密轉網頁純文字備援）
- 3.5 類別圖（Class Diagram — 7 核心實體 + 3 控制器）
- 3.6 循序圖（Sequence Diagram — 雙層 `alt` 分支）
- 3.7 ER 模型圖（ER-Diagram — 7 表 + `operation_logs`）與 CRUD 矩陣
- 3.8 狀態圖（State Diagram）與甘特圖（Gantt Chart）

### 肆、系統開發工具與使用環境
- 4.1 開發工具介紹（Python 3.12、Vanilla JS + ECharts、PyMuPDF、Google GenAI SDK `gemini-3.8-flash`、Firebase Auth、SQLite）
- 4.2 運行環境要求（前端 Firebase Hosting `https://esg-extractor-tku.web.app`；後端 Google Cloud Run `asia-east1` `1Gi` 記憶體；詳細對照見 `docs/TEAM_HANDOFF.md`）

### 伍、系統實作及實驗結果
- 5.1 系統功能模組實作說明
- 5.2 **系統啟動與操作手冊（須附實際操作截圖）**：
  - 截圖 1：登入頁與連點 Logo 8 下展開的四角色測試面板
  - 截圖 2：`ESG-02/06` 上傳 PDF（支援 50 MB 分片上傳）、進度條與原文佐證結果（含網頁純文字備援 & 額度保護）
  - 截圖 3：`ESG-01/03/04` 30 家台灣半導體企業真實永續數據查詢、比較儀表板與 CSV/JSON 下載
  - 截圖 4：`ESG-05` 演算法工程師待補正任務（原頁亮框溯源）與萃取規則清冊維護
  - 截圖 5：`ESG-07` 指導教授品質審查儀表板、隨機抽驗與去識別化操作日誌
- 5.3 實作成果評估與單元測試驗證（`unittest` 72/72 全數通過截圖＋資安強化驗證）
- 5.4 系統價值與限制（System Value、Tangible Value、Intangible Value、Special Issues or Constraints）

### 陸、結論及未來發展
- 6.1 專題結論
- 6.2 未來擴充方向（擴大 Scope 3 供應鏈指標、OCR 掃描檔支援）

---

## 附錄：≤ 12 分鐘實機操作展示影片分鏡腳本（佔 50% 成績，完整版見 `docs/TEAM_HANDOFF.md`）

1. **00:00 - 01:00** 開場簡介專題背景，展示 `https://esg-extractor-tku.web.app` 登入頁（Google／訪客／連點 Logo 8 下測試帳號），以學生帳號 (`STU-01`) 登入。
2. **01:00 - 02:45** 瀏覽 30 家台灣半導體企業比較儀表板（Log 對數切換、搜尋篩選、表頭排序、點擊彈窗跨頁追問）。
3. **02:45 - 04:15** 展示「AI 實證問答」：點擊 `[C1]` 引用標籤開啟 PDF 原頁螢光亮框圖。
4. **04:15 - 06:00** 展示「台灣碳費試算與漂綠檢核」：切換費率方案與 RE100 門檻滑桿、5 維度雷達圖與漂綠紅旗抓包。
5. **06:00 - 07:45** 展示「單據碳盤查與報銷稽核」：代入重複發票攔截、用量異常警示、檢視電子憑證與匯出 ISO 14064-1 CSV。
6. **07:45 - 09:00** 展示 50 MB 大檔分片上傳、網頁純文字備援與指標明細查詢原頁溯源。
7. **09:00 - 11:15** 切換 `ENG-01` 展示原頁亮框補正與規則反推，再切 `SUP-01` 展示品質審查抽樣、單據核准／退件與操作紀錄後總結。
