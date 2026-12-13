"""
Layer 5: Foundation Layer - 台灣碳費試算、單據碳盤查係數、漂綠偵測與規則反推純規則引擎
"""

from __future__ import annotations

import re

from foundation.number_utils import DEFAULT_BLACKLIST, NONE_VALUE, to_tonnes

CARBON_FEE_THRESHOLD_TONNES = 25_000.0
CARBON_FEE_RATES: dict[str, float] = {
    "general": 300.0,
    "preferential_b": 100.0,
    "preferential_a": 50.0,
}
CARBON_FEE_PLAN_LABELS: dict[str, str] = {
    "general": "一般費率 (NT$300/噸)",
    "preferential_b": "自主減量優惠 B (NT$100/噸)",
    "preferential_a": "自主減量優惠 A (NT$50/噸)",
}

BILL_TYPES: dict[str, dict[str, str]] = {
    "electricity": {"label": "台電電費單", "unit": "kWh (度)", "scope": "Scope 2"},
    "water": {"label": "自來水費單", "unit": "m³ (度)", "scope": "Scope 3"},
    "fuel": {"label": "公務車加油發票", "unit": "公升 (L)", "scope": "Scope 1"},
    "travel_hsr": {"label": "高鐵差旅票根", "unit": "km (人公里)", "scope": "Scope 3"},
}

ELECTRICITY_FACTORS: dict[str, float] = {
    "2024": 0.494,
    "2023": 0.495,
    "2022": 0.495,
}
WATER_FACTOR_KG_PER_M3 = 0.162
FUEL_GASOLINE_KG_PER_L = 2.263
HSR_KG_PER_KM = 0.032


def calc_taiwan_carbon_fee(
    emissions_tonnes: float | None,
    rate_twd: float = 300.0,
    threshold_tonnes: float = CARBON_FEE_THRESHOLD_TONNES,
) -> dict:
    """依台灣環境部碳費制度（2.5 萬公噸起徵門檻）試算年碳費與優惠節省空間。"""
    if emissions_tonnes is None or emissions_tonnes <= 0:
        return {
            "taxable_tonnes": 0.0,
            "fee_twd": 0.0,
            "general_fee_twd": 0.0,
            "savings_vs_general_twd": 0.0,
            "over_threshold": False,
        }
    taxable = max(0.0, float(emissions_tonnes) - float(threshold_tonnes))
    fee = round(taxable * float(rate_twd), 0)
    general_fee = round(taxable * CARBON_FEE_RATES["general"], 0)
    return {
        "taxable_tonnes": round(taxable, 1),
        "fee_twd": fee,
        "general_fee_twd": general_fee,
        "savings_vs_general_twd": max(0.0, round(general_fee - fee, 0)),
        "over_threshold": float(emissions_tonnes) >= float(threshold_tonnes),
    }


def calc_bill_carbon_kg(
    bill_type: str,
    usage_amount: float,
    factor_year: str = "2024",
) -> dict:
    """依經濟部電力排碳係數與環境部係數計算單據 CO2e (kg)。"""
    usage = max(0.0, float(usage_amount or 0.0))
    btype = bill_type if bill_type in BILL_TYPES else "electricity"
    meta = BILL_TYPES[btype]
    if btype == "electricity":
        factor = ELECTRICITY_FACTORS.get(str(factor_year), ELECTRICITY_FACTORS["2024"])
    elif btype == "water":
        factor = WATER_FACTOR_KG_PER_M3
    elif btype == "fuel":
        factor = FUEL_GASOLINE_KG_PER_L
    else:
        factor = HSR_KG_PER_KM
    co2e_kg = round(usage * factor, 3)
    return {
        "bill_type": btype,
        "bill_label": meta["label"],
        "usage_unit": meta["unit"],
        "scope_label": meta["scope"],
        "emission_factor": factor,
        "co2e_kg": co2e_kg,
    }


def evaluate_greenwashing_flags(
    company_row: dict,
    sector_avgs: dict,
    yoy_rows: list[dict] | None = None,
) -> list[dict]:
    """評估單一企業的漂綠紅旗與跨年度不一致風險。"""
    flags: list[dict] = []
    em = company_row.get("emissions_tonnes")
    re_pct = company_row.get("renewable_pct")
    water_pct = company_row.get("water_pct")
    sector = company_row.get("sector") or "半導體產業"
    sec_avg = sector_avgs.get(sector) or {}

    avg_em = sec_avg.get("emissions_tonnes")
    avg_water = sec_avg.get("water_pct")

    if em is not None and re_pct is not None and avg_em and em > avg_em and re_pct < 5.0:
        flags.append(
            {
                "code": "GW_HIGH_EMISSION_LOW_RE",
                "severity": "HIGH",
                "title": "高排碳低綠電警訊",
                "detail": f"排放量 {em:,.0f} 噸高於同業均值 ({avg_em:,.0f} 噸)，但再生能源僅 {re_pct:.1f}%",
            }
        )

    if re_pct is not None and re_pct < 10.0:
        flags.append(
            {
                "code": "GW_RE100_LAG",
                "severity": "MEDIUM",
                "title": "RE100 供應鏈轉型落後",
                "detail": f"再生能源比例 {re_pct:.1f}% 低於半導體國際大廠建議門檻 10%",
            }
        )

    if water_pct is not None and avg_water and water_pct + 10.0 < avg_water:
        flags.append(
            {
                "code": "GW_WATER_BELOW_PEER",
                "severity": "MEDIUM",
                "title": "水資源回收顯著低於同業",
                "detail": f"製程水回收率 {water_pct:.1f}% 落後「{sector}」均值 {avg_water:.1f}% 逾 10 個百分點",
            }
        )

    if yoy_rows and len(yoy_rows) >= 2:
        by_year: dict[int, list[dict]] = {}
        for r in yoy_rows:
            yr = int(r.get("year") or 0)
            if yr > 0:
                by_year.setdefault(yr, []).append(r)

        for yr, items in by_year.items():
            vals = [to_tonnes(x.get("scope_1_2_emissions")) for x in items]
            vals = [v for v in vals if v is not None and v > 0]
            if len(vals) >= 2:
                hi, lo = max(vals), min(vals)
                if lo > 0 and (hi - lo) / lo >= 0.15:
                    flags.append(
                        {
                            "code": "GW_RESTATEMENT_DIFF",
                            "severity": "HIGH",
                            "title": "同年度數據重編落差",
                            "detail": f"{yr} 年度多份報告範疇一+二排放落差達 {((hi - lo) / lo) * 100:.1f}%",
                        }
                    )

        years_sorted = sorted(by_year.keys())
        for i in range(1, len(years_sorted)):
            y_prev, y_curr = years_sorted[i - 1], years_sorted[i]
            v_prev = to_tonnes(by_year[y_prev][0].get("scope_1_2_emissions"))
            v_curr = to_tonnes(by_year[y_curr][0].get("scope_1_2_emissions"))
            if v_prev and v_curr and v_prev > 0:
                chg = (v_curr - v_prev) / v_prev
                if chg >= 0.25:
                    flags.append(
                        {
                            "code": "GW_YOY_SURGE",
                            "severity": "HIGH",
                            "title": "排碳年增異常暴衝",
                            "detail": f"{y_prev}→{y_curr} 排放量年增 +{chg * 100:.1f}%（{v_prev:,.0f} → {v_curr:,.0f} 噸）",
                        }
                    )

    return flags


_CANDIDATE_NOISE_TERMS = (
    "碳手印",
    "範疇三",
    "Scope 3",
    "供應鏈",
    "減量目標",
    "客戶端",
    "產品使用階段",
    "碳權抵換",
    "Carbon Handprint",
    "目標",
)


def suggest_rule_from_correction(
    metric_type: str,
    old_value: str,
    new_value: str,
    evidence: str,
    note: str,
) -> dict | None:
    """從演算法工程師補正前後差異與佐證，反推建議新增至 D3 規則清冊的詞彙。"""
    combined = f"{old_value or ''} {evidence or ''} {note or ''}"
    for term in _CANDIDATE_NOISE_TERMS:
        if term in combined and term not in DEFAULT_BLACKLIST:
            return {
                "metric_type": metric_type or "ALL",
                "rule_kind": "BLACKLIST",
                "pattern": term,
                "description": f"由人工補正反推：避免誤抓「{term}」({note or '人工覆核'})",
            }

    if (not old_value or old_value == NONE_VALUE) and new_value and new_value != NONE_VALUE and evidence:
        m = re.search(r"([A-Za-z][A-Za-z0-9\s\-]{2,20}|[\u4e00-\u9fff]{2,8})", evidence)
        if m:
            kw = m.group(1).strip()
            if len(kw) >= 2:
                return {
                    "metric_type": metric_type or "ALL",
                    "rule_kind": "STRONG_KEYWORD",
                    "pattern": kw,
                    "description": f"由漏抓補正反推：提升含有「{kw}」頁面之候選權重",
                }
    return None
