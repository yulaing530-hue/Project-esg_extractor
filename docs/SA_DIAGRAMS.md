# 半導體產業 ESG 指標萃取系統 — 完整 SA/SD 圖表集

> 本文件所有圖表皆與實作程式碼（`foundation/`、`external/`、`data_access/`、`domain/`、`presentation/`）100% 同步，可直接用於 **12/16 實習課 Class Diagram 作業**與 **期末 SA 專題報告書（參、系統概要設計）**。

---

## 1. Use Case Diagram（使用案例圖）

```mermaid
flowchart LR
    Student(["🎓 學生"])
    Researcher(["🔬 研究人員"])
    BaseUser(["👤 使用者"])
    Engineer(["🛠️ 演算法工程師"])
    Supervisor(["🔎 指導教授／管理者"])

    Student --> BaseUser
    Researcher --> BaseUser

    subgraph System["半導體產業 ESG 指標萃取系統"]
        UC1(["ESG-01 查詢企業與指標"])
        UC2(["ESG-02 上傳並解析報告"])
        UC3(["ESG-03 進行指標數據比較"])
        UC4(["ESG-04 下載數據與報告"])
        UC5(["ESG-05 標註與補正數據"])
        UC6(["ESG-06 執行自動數據萃取"])
        UC7(["ESG-07 審查與抽驗數據"])
    end

    BaseUser --> UC1
    BaseUser --> UC2
    BaseUser --> UC3
    UC2 -.->|"«include»"| UC6
    UC2 -.->|"«extend» [解析失敗/加密]"| UC5
    UC3 -.->|"«extend»"| UC4
    Engineer --> UC5
    Supervisor --> UC7
```

---

## 2. Activity Diagram（活動圖 — ESG-02 報告解析與備援萃取流程）

```mermaid
flowchart TD
    Start((開始)) --> U1["使用者登入 (STU-01/RES-01)\n選擇 PDF 或範例報告"]
    U1 --> S1["系統檢查 file_hash 是否重複"]
    S1 -->|重複且未強制重跑| U_Dup["顯示既有萃取結果"] --> End((結束))
    S1 -->|新報告或強制重跑| S2["PDFParserService 檢查加密/損毀/文字層"]
    S2 -->|加密或無文字層| U_Fb["使用者切換公開網頁純文字備援\n(章程 A7 WebFallbackClient)"]
    U_Fb --> S3
    S2 -->|驗證通過| S3["篩選關鍵字候選頁\n呼叫 ExternalLLMGateway (ESG-06)"]
    S3 --> S4["verify_metric 防幻覺與黑名單驗證"]
    S4 -->|通過| S5["寫入 esg_indicators (VALIDATED)"]
    S4 -->|失敗 / 額度降級| S6["標記 NEEDS_REVIEW\n建立 AnnotationTask"]
    S6 --> E1["演算法工程師 (ENG-01)\n檢視原文並補正 (ESG-05)"]
    E1 --> S7["更新為 MANUALLY_CORRECTED\n結案 AnnotationTask"]
    S5 --> U2["提供 ESG-01 查詢 / ESG-03 比較 / ESG-04 匯出"]
    S7 --> U2
    U2 --> End
```

---

## 3. Class Diagram（類別圖 — 含 7 核心實體與 3 控制器）

```mermaid
classDiagram
    class Company {
        +int company_id
        +str name
        +str stock_code
        +str sector
    }
    class ESGReport {
        +int report_id
        +int company_id
        +int year
        +str language
        +str filename
        +str file_hash
        +str source_type
        +str source_url
        +int page_count
        +str status
        +str uploaded_by
    }
    class ESGIndicator {
        +int indicator_id
        +int report_id
        +str metric_type
        +str value
        +int page_num
        +str evidence
        +float confidence_score
        +str status
        +str review_reason
        +mark_corrected(new_value, engineer_code, note)
    }
    class ExtractionRule {
        +int rule_id
        +str metric_type
        +str rule_kind
        +str pattern
        +str description
        +bool is_active
    }
    class AnnotationTask {
        +int task_id
        +int indicator_id
        +str assigned_to
        +str priority
        +str status
        +str reason
        +resolve(note)
    }
    class AuditRecord {
        +int audit_id
        +int indicator_id
        +str auditor_code
        +str result
        +str notes
    }
    class User {
        +int user_id
        +str username
        +str role
        +str operator_code
        +str display_label
        +bool is_active
    }

    class ESGExtractorController {
        +verify_metric(metric_type, value, evidence, raw_text)
        +ingest_pdf(source, filename, company, year, language)
        +ingest_web_fallback(raw_text, source_url, company, year)
    }
    class ComparisonExportController {
        +list_companies()
        +query_indicators(company, year, language, statuses)
        +get_comparison(companies)
        +export_data(rows, fmt, operator_code, role)
    }
    class QualityAuditController {
        +list_pending_tasks()
        +render_indicator_page_png(indicator_id, page_num)
        +correct_indicator(indicator_id, value, engineer_code, note)
        +suggest_rule(metric_type, old_value, new_value, evidence, note)
        +get_g2_dashboard()
        +sample_for_audit(n, seed)
        +submit_audit(indicator_id, auditor_code, result, notes)
    }
    class BillCarbonRecord {
        +int bill_id
        +str org_unit
        +str bill_type
        +str invoice_no
        +str billing_period
        +float usage_amount
        +float emission_factor
        +float co2e_kg
        +str scope_label
        +str audit_status
        +str audit_flags
    }
    class CarbonAuditController {
        +simulate_carbon_fee(rate_twd, plan, min_re_pct)
        +get_greenwashing_report()
        +ingest_bill(org_unit, bill_type, file_bytes, manual_data)
        +get_bill_preview_image(bill_id)
        +review_bill(bill_id, decision, reviewer_code)
        +list_bills(org_unit, bill_type, audit_status)
        +export_iso14064_csv(operator_code, role)
    }
    class EvidenceQAController {
        +ask(question, operator_code, role, llm_gateway, company, year)
    }
    class FirebaseAuthVerifier {
        +str project_id
        +verify_id_token(id_token)
    }
    class AuthController {
        +authenticate(username, password)
        +guest_login()
        +firebase_login(claims)
        +update_user(target_user_id, actor_code, role, is_active)
    }

    Company "1" --> "0..*" ESGReport : owns
    ESGReport "1" --> "1..*" ESGIndicator : contains
    ESGIndicator "1" --> "0..*" AnnotationTask : triggers
    ESGIndicator "1" --> "0..*" AuditRecord : audited_by
    ESGExtractorController ..> ESGReport : creates
    ESGExtractorController ..> ESGIndicator : validates
    ESGExtractorController ..> ExtractionRule : reads
    QualityAuditController ..> AnnotationTask : resolves
    QualityAuditController ..> AuditRecord : records
    CarbonAuditController ..> BillCarbonRecord : audits
    CarbonAuditController ..> ESGIndicator : simulates
    EvidenceQAController ..> ESGIndicator : grounds
    AuthController ..> FirebaseAuthVerifier : verifies
    AuthController ..> User : manages
    User "1" --> "0..*" AuditRecord : performs
```

---

## 4. Sequence Diagram（循序圖 — ESG-02 / ESG-06 / ESG-05）

```mermaid
sequenceDiagram
    actor U as 使用者 (STU-01)
    participant UI as ReportUploadUI
    participant C as ESGExtractorController
    participant PDF as PDFParserService
    participant LLM as ExternalLLMGateway
    participant DB as IndicatorRepository / AuditRepo
    actor E as 演算法工程師 (ENG-01)

    U->>UI: 上傳 PDF + 企業/年度/語系
    UI->>C: ingest_pdf(...)
    C->>PDF: open_pdf(data)
    alt PDF 加密或無文字層
        PDF-->>C: raise PDFValidationError
        C-->>UI: 回傳錯誤並引導網頁純文字備援 (A7)
    else PDF 正常
        PDF-->>C: doc + 候選頁清單
        C->>LLM: call_llm(page_text)
        LLM-->>C: JSON (數值 + 原文佐證)
        C->>C: verify_metric(動態黑名單比對)
        alt 驗證通過
            C->>DB: add_indicator(VALIDATED)
        else 驗證失敗 / 疑似幻覺
            C->>DB: add_indicator(NEEDS_REVIEW)
            C->>DB: create_task(OPEN)
            E->>DB: 檢視待補正任務並寫入補正 (ESG-05)
        end
        C-->>UI: 回傳萃取結果與匯出選項
    end
```

---

## 5. ER-Diagram（實體關聯圖 — 7 核心表 + operation_logs）

```mermaid
erDiagram
    COMPANIES ||--o{ ESG_REPORTS : has
    ESG_REPORTS ||--o{ ESG_INDICATORS : contains
    ESG_INDICATORS ||--o{ ANNOTATION_TASKS : creates
    ESG_INDICATORS ||--o{ AUDIT_RECORDS : verifies
    USERS ||--o{ OPERATION_LOGS : records

    COMPANIES {
        int company_id PK
        varchar name UK
        varchar stock_code
        varchar sector
    }
    ESG_REPORTS {
        int report_id PK
        int company_id FK
        int year
        varchar language
        varchar file_hash UK
        varchar source_type
        varchar status
    }
    ESG_INDICATORS {
        int indicator_id PK
        int report_id FK
        varchar metric_type
        varchar value
        int page_num
        float confidence_score
        varchar status
    }
    EXTRACTION_RULES {
        int rule_id PK
        varchar metric_type
        varchar rule_kind
        varchar pattern
        int is_active
    }
    ANNOTATION_TASKS {
        int task_id PK
        int indicator_id FK
        varchar assigned_to
        varchar status
        text reason
    }
    AUDIT_RECORDS {
        int audit_id PK
        int indicator_id FK
        varchar auditor_code
        varchar result
    }
    USERS {
        int user_id PK
        varchar username UK
        varchar password_hash
        varchar role
        varchar operator_code UK
    }
    OPERATION_LOGS {
        int log_id PK
        varchar operator_code
        varchar role
        varchar action
    }
    BILL_CARBON_RECORDS {
        int bill_id PK
        varchar org_unit
        varchar bill_type
        varchar invoice_no
        varchar billing_period
        float usage_amount
        float co2e_kg
        varchar scope_label
        varchar audit_status
        varchar file_path
        varchar review_status
        varchar reviewed_by
    }
    API_QUOTA_USAGE {
        varchar usage_date PK
        int calls_used
    }
```

---

## 6. 5-Layer Package Diagram（五層架構套件圖）

```mermaid
flowchart TD
    Presentation["Layer 1: web/ + api_server.py\n(Pure Python Web SPA, ECharts,\nREST API, Visual Grounding)"]
    ESGDomain["Layer 2: domain/\n(7 Entities + 4 Controllers\n含 CarbonAuditController)"]
    DataAccess["Layer 3: data_access/\n(DatabaseManager, Repositories,\nBillRepository, FileStorageDAO)"]
    ExternalIntegration["Layer 4: external/\n(PDFParserService, ExternalLLMGateway Vision,\nWebFallbackClient, APIQuotaMonitor)"]
    SystemFoundation["Layer 5: foundation/\n(ConfigManager, CarbonRules, LoggerService,\nAuthRoleHelper, ExportFormatter)"]

    Presentation -->|"«use» #1"| ESGDomain
    Presentation -->|"«use» #6"| SystemFoundation
    ESGDomain -->|"«use» #2"| DataAccess
    ESGDomain -->|"«use» #3"| ExternalIntegration
    DataAccess -->|"«use» #4"| SystemFoundation
    ExternalIntegration -->|"«use» #5"| SystemFoundation
```

---

## 7. State Diagram（狀態圖 — ESGIndicator 生命週期）

```mermaid
stateDiagram-v2
    [*] --> VALIDATED : verify_metric 通過 (confidence >= 0.9)
    [*] --> NEEDS_REVIEW : 未找到數值 / 命中黑名單 / 額度降級
    NEEDS_REVIEW --> MANUALLY_CORRECTED : 演算法工程師執行 ESG-05 補正並結案
    VALIDATED --> MANUALLY_CORRECTED : 工程師覆寫修正
    VALIDATED --> AUDITED_PASS : 指導教授抽驗 PASS (ESG-07)
    MANUALLY_CORRECTED --> AUDITED_PASS : 指導教授抽驗 PASS (ESG-07)
    VALIDATED --> AUDITED_FAIL : 指導教授抽驗 FAIL (轉回修正)
    AUDITED_FAIL --> MANUALLY_CORRECTED : 工程師重新補正
```

---

## 8. Gantt Chart（甘特圖 — 專案 6 個月里程碑）

```mermaid
gantt
    title 半導體產業 ESG 指標萃取系統開發時程 (6 個月)
    dateFormat  YYYY-MM-DD
    section 規劃與分析
    M1 章程與分工確認           :done, m1, 2026-09-01, 30d
    M2 需求分析與原型確認       :done, m2, 2026-10-01, 30d
    section 設計與實作
    M3 五層架構與資料庫建置     :done, m3, 2026-11-01, 30d
    M4 核心 PDF/LLM 萃取流程    :done, m4, 2026-11-15, 30d
    section 驗證與結案
    M5 20家企業測試與S14部署    :active, m5, 2026-12-01, 20d
    M6 試用驗收與期末報告交付   :m6, 2026-12-21, 16d
```

---

## 9. CRUD Matrix（使用案例 × 核心資料實體）

| Use Case | `Company` | `ESGReport` | `ESGIndicator` | `ExtractionRule` | `AnnotationTask` | `AuditRecord` | `User` |
|---|---|---|---|---|---|---|---|
| `ESG-01` 查詢企業與指標 | R | R | R | - | - | - | R |
| `ESG-02` 上傳並解析報告 | C / R | C / R / D | R | R | - | - | R |
| `ESG-03` 指標數據比較 | R | R | R | - | - | - | - |
| `ESG-04` 下載數據與報告 | R | R | R | - | - | - | R |
| `ESG-05` 標註與補正數據 | - | U | R / U | C / R / U | R / U | - | R |
| `ESG-06` 執行自動數據萃取 | - | U | C | R | C | - | - |
| `ESG-07` 審查與抽驗數據 | R | R | R | - | R | C / R | R |
