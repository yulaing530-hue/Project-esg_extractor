"""
Layer 3: Data Management Layer - 開箱即用增量冪等示範資料 (Seed Data)
預載：
1. 4 組預設測試帳號（PBKDF2 雜湊，含去識別化操作代碼 STU-01 / RES-01 / ENG-01 / SUP-01）
2. 預設萃取規則清冊 (ExtractionRule)
3. 30 家台灣半導體企業示範 ESG 報告與 5 項指標 (uploaded_by='SEED_DEMO')
4. 30 筆示範抽驗紀錄 (達成 G2 >= 30 筆 / >= 90% 展示基準)
"""

from __future__ import annotations

import hashlib

from data_access.audit_annotation_repository import AuditAnnotationRepository
from data_access.bill_repository import BillRepository
from data_access.database import DatabaseManager
from data_access.indicator_repository import IndicatorRepository
from data_access.report_repository import ReportRepository
from foundation.carbon_rules import calc_bill_carbon_kg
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
    {"name": "台積電 TSMC", "code": "2330", "sector": "晶圓代工", "lang": "zh-TW", "em": "11,840,000 公噸CO2e", "em_p": 62, "wa": "86.7%", "wa_p": 74, "re": "14.2%", "re_p": 58, "waste": "96.4%", "waste_p": 79, "elec": "24,680,000 MWh", "elec_p": 60, "st": "VALIDATED"},
    {"name": "聯電 UMC", "code": "2303", "sector": "晶圓代工", "lang": "zh-TW", "em": "2,150,400 公噸CO2e", "em_p": 48, "wa": "82.4%", "wa_p": 55, "re": "11.5%", "re_p": 46, "waste": "93.1%", "waste_p": 59, "elec": "4,320,000 MWh", "elec_p": 47, "st": "VALIDATED"},
    {"name": "日月光投控 ASE", "code": "3711", "sector": "封裝測試", "lang": "en", "em": "1,945,200 tCO2e", "em_p": 51, "wa": "78.5%", "wa_p": 60, "re": "16.8%", "re_p": 53, "waste": "91.8%", "waste_p": 63, "elec": "3,890,000 MWh", "elec_p": 50, "st": "VALIDATED"},
    {"name": "聯發科 MediaTek", "code": "2454", "sector": "IC 設計", "lang": "en", "em": "68,420 tCO2e", "em_p": 39, "wa": "72.0%", "wa_p": 44, "re": "22.4%", "re_p": 41, "waste": "89.5%", "waste_p": 48, "elec": "142,500 MWh", "elec_p": 38, "st": "VALIDATED"},
    {"name": "力積電 PSMC", "code": "6770", "sector": "晶圓代工", "lang": "zh-TW", "em": "912,300 公噸CO2e", "em_p": 42, "wa": "81.2%", "wa_p": 49, "re": "8.9%", "re_p": 40, "waste": "90.2%", "waste_p": 52, "elec": "1,850,000 MWh", "elec_p": 41, "st": "CORRECTED"},
    {"name": "世界先進 VIS", "code": "5347", "sector": "晶圓代工", "lang": "zh-TW", "em": "534,800 公噸CO2e", "em_p": 37, "wa": "84.1%", "wa_p": 43, "re": "12.6%", "re_p": 39, "waste": "94.0%", "waste_p": 47, "elec": "1,085,000 MWh", "elec_p": 36, "st": "VALIDATED"},
    {"name": "南亞科 Nanya Tech", "code": "2408", "sector": "記憶體", "lang": "zh-TW", "em": "1,420,000 公噸CO2e", "em_p": 58, "wa": "85.0%", "wa_p": 64, "re": "9.4%", "re_p": 55, "waste": "92.7%", "waste_p": 67, "elec": "2,760,000 MWh", "elec_p": 57, "st": "VALIDATED"},
    {"name": "華邦電 Winbond", "code": "2344", "sector": "記憶體", "lang": "zh-TW", "em": "698,500 公噸CO2e", "em_p": 45, "wa": "79.3%", "wa_p": 52, "re": "10.2%", "re_p": 44, "waste": "91.0%", "waste_p": 56, "elec": "1,410,000 MWh", "elec_p": 44, "st": "VALIDATED"},
    {"name": "旺宏 Macronix", "code": "2337", "sector": "記憶體", "lang": "zh-TW", "em": "412,900 公噸CO2e", "em_p": 41, "wa": "76.8%", "wa_p": 47, "re": "7.8%", "re_p": 39, "waste": "88.9%", "waste_p": 51, "elec": "845,000 MWh", "elec_p": 40, "st": "VALIDATED"},
    {"name": "瑞昱 Realtek", "code": "2379", "sector": "IC 設計", "lang": "en", "em": "24,600 tCO2e", "em_p": 33, "wa": "68.5%", "wa_p": 38, "re": "19.5%", "re_p": 35, "waste": "86.4%", "waste_p": 40, "elec": "52,800 MWh", "elec_p": 32, "st": "VALIDATED"},
    {"name": "聯詠 Novatek", "code": "3034", "sector": "IC 設計", "lang": "zh-TW", "em": "19,850 公噸CO2e", "em_p": 29, "wa": "65.2%", "wa_p": 34, "re": "18.1%", "re_p": 31, "waste": "85.0%", "waste_p": 36, "elec": "41,200 MWh", "elec_p": 28, "st": "VALIDATED"},
    {"name": "矽力-KY Silergy", "code": "6415", "sector": "IC 設計", "lang": "en", "em": "14,320 tCO2e", "em_p": 27, "wa": "61.0%", "wa_p": 31, "re": "15.0%", "re_p": 29, "waste": "82.3%", "waste_p": 33, "elec": "30,400 MWh", "elec_p": 26, "st": "NEEDS_REVIEW"},
    {"name": "穩懋 WIN Semi", "code": "3105", "sector": "化合物半導體", "lang": "zh-TW", "em": "186,400 公噸CO2e", "em_p": 40, "wa": "74.6%", "wa_p": 46, "re": "11.0%", "re_p": 42, "waste": "89.1%", "waste_p": 49, "elec": "378,000 MWh", "elec_p": 39, "st": "VALIDATED"},
    {"name": "環球晶 GlobalWafers", "code": "6488", "sector": "矽晶圓", "lang": "en", "em": "845,100 tCO2e", "em_p": 52, "wa": "80.4%", "wa_p": 59, "re": "21.3%", "re_p": 54, "waste": "93.5%", "waste_p": 62, "elec": "1,720,000 MWh", "elec_p": 51, "st": "VALIDATED"},
    {"name": "中美晶 SAS", "code": "5483", "sector": "矽晶圓", "lang": "zh-TW", "em": "462,700 公噸CO2e", "em_p": 44, "wa": "77.9%", "wa_p": 50, "re": "24.6%", "re_p": 46, "waste": "90.8%", "waste_p": 53, "elec": "940,000 MWh", "elec_p": 43, "st": "VALIDATED"},
    {"name": "欣興 Unimicron", "code": "3037", "sector": "IC 載板", "lang": "zh-TW", "em": "789,200 公噸CO2e", "em_p": 53, "wa": "75.1%", "wa_p": 61, "re": "13.4%", "re_p": 55, "waste": "92.2%", "waste_p": 64, "elec": "1,590,000 MWh", "elec_p": 52, "st": "CORRECTED"},
    {"name": "南電 Nan Ya PCB", "code": "8046", "sector": "IC 載板", "lang": "zh-TW", "em": "512,600 公噸CO2e", "em_p": 46, "wa": "73.4%", "wa_p": 54, "re": "10.8%", "re_p": 48, "waste": "90.5%", "waste_p": 57, "elec": "1,040,000 MWh", "elec_p": 45, "st": "VALIDATED"},
    {"name": "景碩 Kinsus", "code": "3189", "sector": "IC 載板", "lang": "zh-TW", "em": "298,400 公噸CO2e", "em_p": 38, "wa": "71.8%", "wa_p": 45, "re": "9.2%", "re_p": 40, "waste": "88.0%", "waste_p": 48, "elec": "605,000 MWh", "elec_p": 37, "st": "NEEDS_REVIEW"},
    {"name": "京元電子 KYEC", "code": "2449", "sector": "封裝測試", "lang": "zh-TW", "em": "356,900 公噸CO2e", "em_p": 43, "wa": "74.2%", "wa_p": 51, "re": "12.1%", "re_p": 45, "waste": "89.7%", "waste_p": 54, "elec": "725,000 MWh", "elec_p": 42, "st": "VALIDATED"},
    {"name": "力成 Powertech", "code": "6239", "sector": "封裝測試", "lang": "en", "em": "428,750 tCO2e", "em_p": 47, "wa": "76.0%", "wa_p": 56, "re": "14.5%", "re_p": 49, "waste": "91.4%", "waste_p": 58, "elec": "872,000 MWh", "elec_p": 46, "st": "VALIDATED"},
    # --- 新增 10 間台灣半導體代表企業 ---
    {"name": "群聯 Phison", "code": "8299", "sector": "IC 設計", "lang": "zh-TW", "em": "16,480 公噸CO2e", "em_p": 31, "wa": "67.4%", "wa_p": 36, "re": "20.2%", "re_p": 33, "waste": "87.6%", "waste_p": 39, "elec": "34,900 MWh", "elec_p": 30, "st": "VALIDATED"},
    {"name": "祥碩 ASMedia", "code": "5269", "sector": "IC 設計", "lang": "zh-TW", "em": "6,120 公噸CO2e", "em_p": 24, "wa": "62.8%", "wa_p": 28, "re": "23.5%", "re_p": 26, "waste": "84.2%", "waste_p": 30, "elec": "13,100 MWh", "elec_p": 23, "st": "VALIDATED"},
    {"name": "世芯-KY Alchip", "code": "3661", "sector": "IC 設計", "lang": "en", "em": "9,840 tCO2e", "em_p": 26, "wa": "64.0%", "wa_p": 30, "re": "26.0%", "re_p": 28, "waste": "86.0%", "waste_p": 32, "elec": "21,400 MWh", "elec_p": 25, "st": "VALIDATED"},
    {"name": "創意 GUC", "code": "3443", "sector": "IC 設計", "lang": "en", "em": "12,350 tCO2e", "em_p": 28, "wa": "69.1%", "wa_p": 32, "re": "25.4%", "re_p": 30, "waste": "88.5%", "waste_p": 35, "elec": "26,800 MWh", "elec_p": 27, "st": "VALIDATED"},
    {"name": "信驊 ASPEED", "code": "5274", "sector": "IC 設計", "lang": "zh-TW", "em": "4,280 公噸CO2e", "em_p": 22, "wa": "60.5%", "wa_p": 25, "re": "28.4%", "re_p": 24, "waste": "85.9%", "waste_p": 27, "elec": "9,400 MWh", "elec_p": 21, "st": "VALIDATED"},
    {"name": "譜瑞-KY Parade", "code": "4966", "sector": "IC 設計", "lang": "en", "em": "8,910 tCO2e", "em_p": 25, "wa": "63.2%", "wa_p": 29, "re": "21.8%", "re_p": 27, "waste": "83.7%", "waste_p": 31, "elec": "19,200 MWh", "elec_p": 24, "st": "VALIDATED"},
    {"name": "南茂 ChipMOS", "code": "8150", "sector": "封裝測試", "lang": "zh-TW", "em": "264,300 公噸CO2e", "em_p": 41, "wa": "75.8%", "wa_p": 48, "re": "13.2%", "re_p": 43, "waste": "90.1%", "waste_p": 50, "elec": "538,000 MWh", "elec_p": 40, "st": "VALIDATED"},
    {"name": "頎邦 Chipbond", "code": "6147", "sector": "封裝測試", "lang": "zh-TW", "em": "218,600 公噸CO2e", "em_p": 39, "wa": "73.9%", "wa_p": 45, "re": "11.7%", "re_p": 41, "waste": "89.4%", "waste_p": 47, "elec": "445,000 MWh", "elec_p": 38, "st": "CORRECTED"},
    {"name": "漢磊 Episil", "code": "3707", "sector": "化合物半導體", "lang": "zh-TW", "em": "112,400 公噸CO2e", "em_p": 35, "wa": "72.5%", "wa_p": 40, "re": "9.8%", "re_p": 37, "waste": "87.2%", "waste_p": 42, "elec": "229,000 MWh", "elec_p": 34, "st": "NEEDS_REVIEW"},
    {"name": "合晶 Wafer Works", "code": "6182", "sector": "矽晶圓", "lang": "zh-TW", "em": "245,900 公噸CO2e", "em_p": 40, "wa": "78.1%", "wa_p": 46, "re": "15.6%", "re_p": 42, "waste": "91.6%", "waste_p": 49, "elec": "498,000 MWh", "elec_p": 39, "st": "VALIDATED"},
]


def _build_demo_metrics(item: dict, ind_status: str, em_reason: str | None) -> list[dict]:
    lang = item["lang"]
    em_unit = "公噸CO2e" if lang == "zh-TW" else "tCO2e"
    return [
        {
            "metric_type": "scope_1_2_emissions",
            "value": item["em"],
            "unit": em_unit,
            "page_num": item["em_p"],
            "evidence": f"[示範資料] 2024 年度自身營運範疇一與範疇二排放量為 {item['em']}",
            "confidence_score": 0.68 if ind_status == STATUS_NEEDS_REVIEW else 0.96,
            "status": ind_status,
            "review_reason": em_reason,
            "updated_by": "ENG-01" if ind_status == STATUS_CORRECTED else "SEED_DEMO",
        },
        {
            "metric_type": "water_recycling_rate",
            "value": item["wa"],
            "unit": "%",
            "page_num": item["wa_p"],
            "evidence": f"[示範資料] 2024 年度製程用水回收率達 {item['wa']}",
            "confidence_score": 0.95,
            "status": STATUS_VALIDATED,
            "review_reason": None,
            "updated_by": "SEED_DEMO",
        },
        {
            "metric_type": "renewable_energy_ratio",
            "value": item["re"],
            "unit": "%",
            "page_num": item["re_p"],
            "evidence": f"[示範資料] 2024 年度再生能源使用比例達 {item['re']}",
            "confidence_score": 0.94,
            "status": STATUS_VALIDATED,
            "review_reason": None,
            "updated_by": "SEED_DEMO",
        },
        {
            "metric_type": "waste_recycling_rate",
            "value": item["waste"],
            "unit": "%",
            "page_num": item["waste_p"],
            "evidence": f"[示範資料] 2024 年度廢棄物回收再利用率達 {item['waste']}",
            "confidence_score": 0.94,
            "status": STATUS_VALIDATED,
            "review_reason": None,
            "updated_by": "SEED_DEMO",
        },
        {
            "metric_type": "electricity_consumption",
            "value": item["elec"],
            "unit": "MWh",
            "page_num": item["elec_p"],
            "evidence": f"[示範資料] 2024 年度全廠區總用電量為 {item['elec']}",
            "confidence_score": 0.95,
            "status": STATUS_VALIDATED,
            "review_reason": None,
            "updated_by": "SEED_DEMO",
        },
    ]


def seed_if_empty(db: DatabaseManager) -> None:
    """增量冪等初始化：可無痛從舊版 20 家×2 指標升級至 30 家×5 指標，不覆蓋既有手動資料。"""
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

    # 2. 增量補齊預設萃取規則清冊
    existing_rules = {(r["rule_kind"], r["pattern"]) for r in indicator_repo.list_rules()}
    for kw in DEFAULT_STRONG_KEYWORDS:
        if ("STRONG_KEYWORD", kw) not in existing_rules:
            indicator_repo.add_rule("ALL", "STRONG_KEYWORD", kw, "高權重強關鍵字", "SYSTEM")
    for kw in DEFAULT_KEYWORDS:
        if kw not in DEFAULT_STRONG_KEYWORDS and ("KEYWORD", kw) not in existing_rules:
            indicator_repo.add_rule("ALL", "KEYWORD", kw, "一般候選頁關鍵字", "SYSTEM")
    for blk in DEFAULT_BLACKLIST:
        if ("BLACKLIST", blk) not in existing_rules:
            indicator_repo.add_rule("scope_1_2_emissions", "BLACKLIST", blk, "排除範疇三與碳手印干擾詞", "SYSTEM")

    # 3. 若已有手動測試資料且無 SEED_DEMO 記錄，保持原測試環境（避免干擾單元測試）
    existing_reports = report_repo.count_reports()
    has_seed_demo = bool(db.run("SELECT 1 FROM esg_reports WHERE uploaded_by = 'SEED_DEMO' LIMIT 1", fetch="one"))
    if existing_reports > 0 and not has_seed_demo:
        return

    st_map = {
        "VALIDATED": STATUS_VALIDATED,
        "CORRECTED": STATUS_CORRECTED,
        "NEEDS_REVIEW": STATUS_NEEDS_REVIEW,
    }
    seeded_indicator_ids: list[int] = []
    added_companies = 0

    for item in DEMO_COMPANIES:
        fake_hash = hashlib.sha256(f"SEED_DEMO_{item['code']}_2024".encode("utf-8")).hexdigest()
        existing_rep = report_repo.find_report_by_hash(fake_hash)
        ind_status = st_map[item["st"]]
        em_reason = (
            "跨欄表格格式複雜，請演算法工程師核對"
            if ind_status == STATUS_NEEDS_REVIEW
            else ("人工確認表格數據並補正" if ind_status == STATUS_CORRECTED else None)
        )

        if existing_rep:
            rid = existing_rep["report_id"]
            existing_types = {m["metric_type"] for m in indicator_repo.list_indicators(report_id=rid)}
        else:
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
            existing_types = set()
            added_companies += 1

        for spec in _build_demo_metrics(item, ind_status, em_reason):
            if spec["metric_type"] in existing_types:
                continue
            iid = indicator_repo.add_indicator(report_id=rid, **spec)
            if spec["status"] == STATUS_NEEDS_REVIEW:
                audit_repo.create_task(iid, reason=em_reason or "需人工確認", assigned_to="ENG-01", priority="HIGH")
            else:
                seeded_indicator_ids.append(iid)

        if not existing_rep:
            report_repo.update_report_status(
                rid, REPORT_NEEDS_REVIEW if ind_status == STATUS_NEEDS_REVIEW else REPORT_COMPLETED
            )

    # 4. 確保至少有 30 筆抽驗基準紀錄
    if not audit_repo.list_audits() and seeded_indicator_ids:
        for idx, iid in enumerate(seeded_indicator_ids[:30]):
            result = "FAIL" if idx in (12, 25) else "PASS"
            note = "示範核對：單位格式待微調" if result == "FAIL" else "示範核對：與報告書原文一致"
            audit_repo.add_audit(iid, auditor_code="SUP-01", result=result, notes=note)

    if added_companies > 0:
        audit_repo.log_operation(
            "SYSTEM",
            "system",
            "SEED_INIT",
            f"已同步 {len(DEMO_COMPANIES)} 家台灣半導體企業 × 5 項 ESG 指標示範資料",
        )

    seed_bills_if_empty(db)


DEMO_BILLS: list[dict] = [
    {"org": "淡江資管智慧製造實驗室", "type": "electricity", "vendor": "台灣電力公司", "inv": "AB-84920131", "acc": "05-12-3456-78-9", "period": "2026-07", "usage": 1820.0, "twd": 6840.0},
    {"org": "淡江資管智慧製造實驗室", "type": "electricity", "vendor": "台灣電力公司", "inv": "AB-84920132", "acc": "05-12-3456-78-9", "period": "2026-08", "usage": 2150.0, "twd": 8120.0},
    {"org": "淡江資管智慧製造實驗室", "type": "electricity", "vendor": "台灣電力公司", "inv": "AB-84920133", "acc": "05-12-3456-78-9", "period": "2026-09", "usage": 1940.0, "twd": 7250.0},
    {"org": "淡江資管智慧製造實驗室", "type": "electricity", "vendor": "台灣電力公司", "inv": "AB-84920134", "acc": "05-12-3456-78-9", "period": "2026-10", "usage": 2080.0, "twd": 7800.0},
    # 故意重複發票號碼 AB-84920134 展示報銷重複稽核
    {"org": "淡江資管智慧製造實驗室", "type": "electricity", "vendor": "台灣電力公司", "inv": "AB-84920134", "acc": "05-12-3456-78-9", "period": "2026-10", "usage": 2080.0, "twd": 7800.0, "flags": "DUPLICATE_INVOICE: 與 #4 重複發票號碼 AB-84920134", "status": "FLAGGED"},
    {"org": "晶圓封裝協力廠 A 棟", "type": "electricity", "vendor": "台灣電力公司", "inv": "CD-33104811", "acc": "07-88-1122-33-0", "period": "2026-08", "usage": 48200.0, "twd": 182400.0},
    {"org": "晶圓封裝協力廠 A 棟", "type": "electricity", "vendor": "台灣電力公司", "inv": "CD-33104812", "acc": "07-88-1122-33-0", "period": "2026-09", "usage": 49500.0, "twd": 187500.0},
    # 異常度數暴衝
    {"org": "晶圓封裝協力廠 A 棟", "type": "electricity", "vendor": "台灣電力公司", "inv": "CD-33104813", "acc": "07-88-1122-33-0", "period": "2026-10", "usage": 146000.0, "twd": 554800.0, "flags": "USAGE_SPIKE: 用量高於同單位歷史均值 2.9x", "status": "WARNING"},
    {"org": "晶圓封裝協力廠 A 棟", "type": "water", "vendor": "台灣自來水公司", "inv": "WT-55201901", "acc": "11-049281-2", "period": "2026-09", "usage": 1240.0, "twd": 15200.0},
    {"org": "無塵室工程研發中心", "type": "fuel", "vendor": "台灣中油", "inv": "OL-77410293", "acc": "ABC-8899", "period": "2026-09", "usage": 185.0, "twd": 5550.0},
    {"org": "無塵室工程研發中心", "type": "travel_hsr", "vendor": "台灣高鐵", "inv": "HR-99012341", "acc": "南港-左營", "period": "2026-10", "usage": 345.0, "twd": 1530.0},
    {"org": "無塵室工程研發中心", "type": "travel_hsr", "vendor": "台灣高鐵", "inv": "HR-99012342", "acc": "板橋-新竹", "period": "2026-10", "usage": 62.0, "twd": 290.0},
]


def seed_bills_if_empty(db: DatabaseManager) -> None:
    bill_repo = BillRepository(db)
    if bill_repo.count_bills() > 0:
        return
    for b in DEMO_BILLS:
        calc = calc_bill_carbon_kg(b["type"], b["usage"], factor_year="2024")
        bill_repo.insert_bill(
            org_unit=b["org"],
            bill_type=b["type"],
            vendor=b["vendor"],
            invoice_no=b["inv"],
            account_no=b["acc"],
            billing_period=b["period"],
            usage_amount=b["usage"],
            usage_unit=calc["usage_unit"],
            amount_twd=b["twd"],
            emission_factor=calc["emission_factor"],
            co2e_kg=calc["co2e_kg"],
            scope_label=calc["scope_label"],
            audit_flags=b.get("flags", ""),
            audit_status=b.get("status", "OK"),
            source_filename="seed_demo_bill.png",
            raw_evidence=f"Demo 預載單據 {b['inv']} ({b['usage']} {calc['usage_unit']})",
            uploaded_by="SEED_DEMO",
            review_status="PENDING" if b.get("status") in ("FLAGGED", "WARNING") else "NONE",
        )


def seed_multiyear_tsmc_2025(db: DatabaseManager) -> None:
    """增量補齊台積電 2025 (民國 114 年) 實測報告書與實體 PDF 節錄頁碼溯源。"""
    has_seed_demo = bool(db.run("SELECT 1 FROM esg_reports WHERE uploaded_by = 'SEED_DEMO' LIMIT 1", fetch="one"))
    if not has_seed_demo:
        return

    report_repo = ReportRepository(db)
    indicator_repo = IndicatorRepository(db)
    audit_repo = AuditAnnotationRepository(db)

    tsmc_2025_hash = hashlib.sha256(b"SEED_REAL_TSMC_2025").hexdigest()
    if report_repo.find_report_by_hash(tsmc_2025_hash):
        return

    rid = report_repo.insert_report(
        company_name="台積電 TSMC",
        year=2025,
        filename="2025_TSMC_ESGReport.pdf",
        file_hash=tsmc_2025_hash,
        file_path="data_access/assets/tsmc_2025_excerpt.pdf",
        page_count=238,
        uploaded_by="SEED_REAL_PDF",
        language="zh-TW",
        source_type="PDF",
        stock_code="2330",
        sector="晶圓代工",
    )
    real_metrics = [
        {
            "metric_type": "scope_1_2_emissions",
            "value": "13,327,061 公噸CO2e",
            "unit": "公噸CO2e",
            "page_num": 102,
            "evidence": "製造端溫室氣體排放：範疇一 2,196,493（16%）；範疇二 11,130,568（84%），合計 13,327,061 公噸CO2e",
            "confidence_score": 0.99,
            "status": STATUS_VALIDATED,
            "review_reason": None,
            "updated_by": "SEED_REAL_PDF",
        },
        {
            "metric_type": "water_recycling_rate",
            "value": "88.1%",
            "unit": "%",
            "page_num": 111,
            "evidence": "民國114年平均製程用水回收率達 88.1%，總回收水量 318.94 百萬立方公尺",
            "confidence_score": 0.99,
            "status": STATUS_VALIDATED,
            "review_reason": None,
            "updated_by": "SEED_REAL_PDF",
        },
        {
            "metric_type": "renewable_energy_ratio",
            "value": "20.1%",
            "unit": "%",
            "page_num": 91,
            "evidence": "民國114年成果：海外子公司使用再生能源比例100%；再生能源使用比例占全公司用電量20.1%",
            "confidence_score": 0.99,
            "status": STATUS_VALIDATED,
            "review_reason": None,
            "updated_by": "SEED_REAL_PDF",
        },
        {
            "metric_type": "waste_recycling_rate",
            "value": "98.0%",
            "unit": "%",
            "page_num": 116,
            "evidence": "民國114年，全球廢棄物回收率達 98%，台灣廠區掩埋率連續 16 年低於1%，維持UL2799鉑金級驗證",
            "confidence_score": 0.99,
            "status": STATUS_VALIDATED,
            "review_reason": None,
            "updated_by": "SEED_REAL_PDF",
        },
        {
            "metric_type": "electricity_consumption",
            "value": "28,770,000 MWh",
            "unit": "MWh",
            "page_num": 102,
            "evidence": "民國114年能源總消耗量：非再生能源電力 229.9 億度、再生能源電力 57.8 億度（合計 287.7 億度 / 28,770,000 MWh）",
            "confidence_score": 0.99,
            "status": STATUS_VALIDATED,
            "review_reason": None,
            "updated_by": "SEED_REAL_PDF",
        },
    ]
    for spec in real_metrics:
        indicator_repo.add_indicator(report_id=rid, **spec)
    report_repo.update_report_status(rid, REPORT_COMPLETED)
    audit_repo.log_operation(
        "SYSTEM",
        "system",
        "SEED_TSMC_2025",
        "已匯入 2025_TSMC_ESGReport.pdf 實體五項 ESG 指標與 PDF 頁碼溯源",
    )
