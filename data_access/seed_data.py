"""
Layer 3: Data Management Layer - 開箱即用冪等示範資料 (Seed Data)
預載：
1. 4 組預設測試帳號（PBKDF2 雜湊，含去識別化操作代碼 STU-01 / RES-01 / ENG-01 / SUP-01）
2. 預設萃取規則清冊 (ExtractionRule)
3. 20 家台灣半導體企業示範 ESG 報告與指標 (uploaded_by='SEED_DEMO')
4. 30 筆示範抽驗紀錄 (達成 G2 >= 30 筆 / >= 90% 展示基準)
"""

from __future__ import annotations

import hashlib

from data_access.audit_annotation_repository import AuditAnnotationRepository
from data_access.database import DatabaseManager
from data_access.indicator_repository import IndicatorRepository
from data_access.report_repository import ReportRepository
from foundation.auth_role_helper import (
    ROLE_ENGINEER,
    ROLE_RESEARCHER,
    ROLE_STUDENT,
    ROLE_SUPERVISOR,
    AuthRoleHelper,
)
from foundation.number_utils import (
    DEFAULT_BLACKLIST,
    DEFAULT_KEYWORDS,
    DEFAULT_STRONG_KEYWORDS,
    REPORT_COMPLETED,
    REPORT_NEEDS_REVIEW,
    STATUS_CORRECTED,
    STATUS_NEEDS_REVIEW,
    STATUS_VALIDATED,
)

DEFAULT_ACCOUNTS: list[dict] = [
    {
        "username": "student",
        "password": "esg2026",
        "role": ROLE_STUDENT,
        "operator_code": "STU-01",
        "display_label": "學生測試帳號 (STU-01)",
    },
    {
        "username": "researcher",
        "password": "esg2026",
        "role": ROLE_RESEARCHER,
        "operator_code": "RES-01",
        "display_label": "研究人員測試帳號 (RES-01)",
    },
    {
        "username": "engineer",
        "password": "esg2026",
        "role": ROLE_ENGINEER,
        "operator_code": "ENG-01",
        "display_label": "演算法工程師帳號 (ENG-01)",
    },
    {
        "username": "supervisor",
        "password": "esg2026",
        "role": ROLE_SUPERVISOR,
        "operator_code": "SUP-01",
        "display_label": "指導教授／管理者 (SUP-01)",
    },
]

DEMO_COMPANIES: list[dict] = [
    {"name": "台積電 TSMC", "code": "2330", "sector": "晶圓代工", "lang": "zh-TW", "em": "11,840,000 公噸CO2e", "em_p": 62, "wa": "86.7%", "wa_p": 74, "st": "VALIDATED"},
    {"name": "聯電 UMC", "code": "2303", "sector": "晶圓代工", "lang": "zh-TW", "em": "2,150,400 公噸CO2e", "em_p": 48, "wa": "82.4%", "wa_p": 55, "st": "VALIDATED"},
    {"name": "日月光投控 ASE", "code": "3711", "sector": "封裝測試", "lang": "en", "em": "1,945,200 tCO2e", "em_p": 51, "wa": "78.5%", "wa_p": 60, "st": "VALIDATED"},
    {"name": "聯發科 MediaTek", "code": "2454", "sector": "IC 設計", "lang": "en", "em": "68,420 tCO2e", "em_p": 39, "wa": "72.0%", "wa_p": 44, "st": "VALIDATED"},
    {"name": "力積電 PSMC", "code": "6770", "sector": "晶圓代工", "lang": "zh-TW", "em": "912,300 公噸CO2e", "em_p": 42, "wa": "81.2%", "wa_p": 49, "st": "CORRECTED"},
    {"name": "世界先進 VIS", "code": "5347", "sector": "晶圓代工", "lang": "zh-TW", "em": "534,800 公噸CO2e", "em_p": 37, "wa": "84.1%", "wa_p": 43, "st": "VALIDATED"},
    {"name": "南亞科 Nanya Tech", "code": "2408", "sector": "記憶體", "lang": "zh-TW", "em": "1,420,000 公噸CO2e", "em_p": 58, "wa": "85.0%", "wa_p": 64, "st": "VALIDATED"},
    {"name": "華邦電 Winbond", "code": "2344", "sector": "記憶體", "lang": "zh-TW", "em": "698,500 公噸CO2e", "em_p": 45, "wa": "79.3%", "wa_p": 52, "st": "VALIDATED"},
    {"name": "旺宏 Macronix", "code": "2337", "sector": "記憶體", "lang": "zh-TW", "em": "412,900 公噸CO2e", "em_p": 41, "wa": "76.8%", "wa_p": 47, "st": "VALIDATED"},
    {"name": "瑞昱 Realtek", "code": "2379", "sector": "IC 設計", "lang": "en", "em": "24,600 tCO2e", "em_p": 33, "wa": "68.5%", "wa_p": 38, "st": "VALIDATED"},
    {"name": "聯詠 Novatek", "code": "3034", "sector": "IC 設計", "lang": "zh-TW", "em": "19,850 公噸CO2e", "em_p": 29, "wa": "65.2%", "wa_p": 34, "st": "VALIDATED"},
    {"name": "矽力-KY Silergy", "code": "6415", "sector": "IC 設計", "lang": "en", "em": "14,320 tCO2e", "em_p": 27, "wa": "61.0%", "wa_p": 31, "st": "NEEDS_REVIEW"},
    {"name": "穩懋 WIN Semi", "code": "3105", "sector": "化合物半導體", "lang": "zh-TW", "em": "186,400 公噸CO2e", "em_p": 40, "wa": "74.6%", "wa_p": 46, "st": "VALIDATED"},
    {"name": "環球晶 GlobalWafers", "code": "6488", "sector": "矽晶圓", "lang": "en", "em": "845,100 tCO2e", "em_p": 52, "wa": "80.4%", "wa_p": 59, "st": "VALIDATED"},
    {"name": "中美晶 SAS", "code": "5483", "sector": "矽晶圓", "lang": "zh-TW", "em": "462,700 公噸CO2e", "em_p": 44, "wa": "77.9%", "wa_p": 50, "st": "VALIDATED"},
    {"name": "欣興 Unimicron", "code": "3037", "sector": "IC 載板", "lang": "zh-TW", "em": "789,200 公噸CO2e", "em_p": 53, "wa": "75.1%", "wa_p": 61, "st": "CORRECTED"},
    {"name": "南電 Nan Ya PCB", "code": "8046", "sector": "IC 載板", "lang": "zh-TW", "em": "512,600 公噸CO2e", "em_p": 46, "wa": "73.4%", "wa_p": 54, "st": "VALIDATED"},
    {"name": "景碩 Kinsus", "code": "3189", "sector": "IC 載板", "lang": "zh-TW", "em": "298,400 公噸CO2e", "em_p": 38, "wa": "71.8%", "wa_p": 45, "st": "NEEDS_REVIEW"},
    {"name": "京元電子 KYEC", "code": "2449", "sector": "封裝測試", "lang": "zh-TW", "em": "356,900 公噸CO2e", "em_p": 43, "wa": "74.2%", "wa_p": 51, "st": "VALIDATED"},
    {"name": "力成 Powertech", "code": "6239", "sector": "封裝測試", "lang": "en", "em": "428,750 tCO2e", "em_p": 47, "wa": "76.0%", "wa_p": 56, "st": "VALIDATED"},
]


def seed_if_empty(db: DatabaseManager) -> None:
    """冪等初始化預設帳號、萃取規則與 20 家台灣半導體企業示範資料。"""
    audit_repo = AuditAnnotationRepository(db)
    report_repo = ReportRepository(db)
    indicator_repo = IndicatorRepository(db)

    # 1. 預設 4 組測試帳號
    for acc in DEFAULT_ACCOUNTS:
        if not audit_repo.get_user_by_username(acc["username"]):
            pw_hash, salt = AuthRoleHelper.hash_password(acc["password"])
            audit_repo.create_user(
                username=acc["username"],
                password_hash=pw_hash,
                salt=salt,
                role=acc["role"],
                operator_code=acc["operator_code"],
                display_label=acc["display_label"],
            )

    # 2. 預設萃取規則清冊
    if not indicator_repo.list_rules():
        for kw in DEFAULT_STRONG_KEYWORDS:
            indicator_repo.add_rule("ALL", "STRONG_KEYWORD", kw, "高權重強關鍵字", "SYSTEM")
        for kw in DEFAULT_KEYWORDS:
            if kw not in DEFAULT_STRONG_KEYWORDS:
                indicator_repo.add_rule("ALL", "KEYWORD", kw, "一般候選頁關鍵字", "SYSTEM")
        for blk in DEFAULT_BLACKLIST:
            indicator_repo.add_rule("scope_1_2_emissions", "BLACKLIST", blk, "排除範疇三與碳手印干擾詞", "SYSTEM")

    # 3. 20 家台灣半導體企業示範資料
    if report_repo.count_companies() > 0:
        return

    seeded_indicator_ids: list[int] = []
    for item in DEMO_COMPANIES:
        fake_hash = hashlib.sha256(f"SEED_DEMO_{item['code']}_2024".encode("utf-8")).hexdigest()
        rid = report_repo.insert_report(
            company_name=item["name"],
            year=2024,
            filename=f"2024_{item['code']}_ESG_Demo.pdf",
            file_hash=fake_hash,
            file_path=None,
            page_count=120,
            uploaded_by="SEED_DEMO",
            language=item["lang"],
            source_type="PDF",
            stock_code=item["code"],
            sector=item["sector"],
        )

        st_map = {
            "VALIDATED": STATUS_VALIDATED,
            "CORRECTED": STATUS_CORRECTED,
            "NEEDS_REVIEW": STATUS_NEEDS_REVIEW,
        }
        ind_status = st_map[item["st"]]
        em_reason = "跨欄表格格式複雜，請演算法工程師核對" if ind_status == STATUS_NEEDS_REVIEW else (
            "人工確認表格數據並補正" if ind_status == STATUS_CORRECTED else None
        )

        id_em = indicator_repo.add_indicator(
            report_id=rid,
            metric_type="scope_1_2_emissions",
            value=item["em"],
            unit="公噸CO2e" if item["lang"] == "zh-TW" else "tCO2e",
            page_num=item["em_p"],
            evidence=f"[示範資料] 2024 年度自身營運範疇一與範疇二排放量為 {item['em']}",
            confidence_score=0.68 if ind_status == STATUS_NEEDS_REVIEW else 0.96,
            status=ind_status,
            review_reason=em_reason,
            updated_by="ENG-01" if ind_status == STATUS_CORRECTED else "SEED_DEMO",
        )
        id_wa = indicator_repo.add_indicator(
            report_id=rid,
            metric_type="water_recycling_rate",
            value=item["wa"],
            unit="%",
            page_num=item["wa_p"],
            evidence=f"[示範資料] 2024 年度製程用水回收率達 {item['wa']}",
            confidence_score=0.95,
            status=STATUS_VALIDATED,
            updated_by="SEED_DEMO",
        )

        if ind_status == STATUS_NEEDS_REVIEW:
            audit_repo.create_task(id_em, reason=em_reason or "需人工確認", assigned_to="ENG-01", priority="HIGH")
            report_repo.update_report_status(rid, REPORT_NEEDS_REVIEW)
        else:
            report_repo.update_report_status(rid, REPORT_COMPLETED)
            seeded_indicator_ids.extend([id_em, id_wa])

    # 4. 建立 30 筆示範抽驗紀錄 (28 PASS / 2 FAIL -> 93.3%，對應章程 G2 >= 30 筆 / >= 90%)
    for idx, iid in enumerate(seeded_indicator_ids[:30]):
        result = "FAIL" if idx in (12, 25) else "PASS"
        note = "示範核對：單位格式待微調" if result == "FAIL" else "示範核對：與報告書原文一致"
        audit_repo.add_audit(iid, auditor_code="SUP-01", result=result, notes=note)

    audit_repo.log_operation("SYSTEM", "system", "SEED_INIT", "已載入 20 家台灣半導體企業示範資料與 30 筆抽驗基準")
