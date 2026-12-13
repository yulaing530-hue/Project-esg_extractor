"""
Layer 2: Problem Domain Layer - 實證優先 AI 問答控制器 (EvidenceQAController)
嚴格綁定資料庫指標與 PDF 原文頁碼片段，阻擋模型編造不存在的引用與數值。
"""

from __future__ import annotations

import re

from data_access.audit_annotation_repository import AuditAnnotationRepository
from data_access.indicator_repository import IndicatorRepository
from data_access.report_repository import ReportRepository
from external.external_llm_gateway import ExternalLLMGateway, LLMError
from external.pdf_parser_service import PDFParserService
from foundation.carbon_rules import calc_taiwan_carbon_fee
from foundation.number_utils import METRIC_TYPES

_COMPANY_ALIASES: dict[str, tuple[str, ...]] = {
    "台積電 TSMC": ("台積電", "tsmc", "2330", "台積"),
    "聯電 UMC": ("聯電", "umc", "2303"),
    "日月光投控 ASE": ("日月光", "ase", "3711"),
    "聯發科 MediaTek": ("聯發科", "mediatek", "2454"),
    "力積電 PSMC": ("力積電", "psmc", "6770"),
    "世界先進 VIS": ("世界先進", "vis", "5347"),
    "南亞科 Nanya Tech": ("南亞科", "nanya", "2408"),
    "華邦電 Winbond": ("華邦電", "winbond", "2344"),
    "旺宏 Macronix": ("旺宏", "macronix", "2337"),
    "中美晶 SAS": ("中美晶", "sas", "5483"),
    "環球晶 GlobalWafers": ("環球晶", "globalwafers", "6488"),
    "欣興 Unimicron": ("欣興", "unimicron", "3037"),
}

_METRIC_HINTS: dict[str, tuple[str, ...]] = {
    "scope_1_2_emissions": ("碳排", "排放", "溫室氣體", "範疇", "co2", "碳費", "減碳"),
    "water_recycling_rate": ("水", "回收率", "用水", "製程水"),
    "renewable_energy_ratio": ("再生能源", "綠電", "re100", "re60", "光電"),
    "waste_recycling_rate": ("廢棄物", "再利用", "掩埋", "ul2799", "資源循環"),
    "electricity_consumption": ("用電", "電力", "mwh", "億度", "節能", "euv"),
}


class EvidenceQAController:
    def __init__(
        self,
        report_repo: ReportRepository,
        indicator_repo: IndicatorRepository,
        audit_repo: AuditAnnotationRepository,
    ) -> None:
        self.report_repo = report_repo
        self.indicator_repo = indicator_repo
        self.audit_repo = audit_repo

    @staticmethod
    def _score_row(question_low: str, row: dict) -> int:
        score = 0
        cname = str(row.get("company_name") or "")
        cname_low = cname.lower()
        for part in cname_low.split():
            if len(part) >= 2 and part in question_low:
                score += 12
        for alias in _COMPANY_ALIASES.get(cname, ()):
            if alias in question_low:
                score += 14
        mt = row.get("metric_type") or ""
        for kw in _METRIC_HINTS.get(mt, ()):
            if kw in question_low:
                score += 6
        yr = str(row.get("year") or "")
        if yr and yr in question_low:
            score += 5
        if row.get("file_path"):
            score += 2
        return score

    @staticmethod
    def _deterministic_answer(question: str, context_items: list[dict]) -> dict:
        if not context_items:
            return {
                "answer": "目前資料庫中找不到與該問題直接相關的已驗證 ESG 指標紀錄，請嘗試指定企業名稱（如台積電 TSMC）或指標類型。",
                "citation_ids": [],
            }
        top = context_items[:6]
        lines = [f"根據資料庫與報告書原文檢索（共匹配 {len(top)} 筆實證）："]
        cids = []
        for item in top:
            cids.append(item["ref_id"])
            lbl = item.get("metric_label") or item.get("metric_type")
            lines.append(f"• {item['company_name']}（{item['year']}）{lbl}：{item['value']} [{item['ref_id']}]")
        return {"answer": "\n".join(lines), "citation_ids": cids}

    def ask(
        self,
        question: str,
        operator_code: str,
        role: str,
        llm_gateway: ExternalLLMGateway | None = None,
        company: str | None = None,
        year: int | None = None,
    ) -> dict:
        clean_q = (question or "").strip()
        if not clean_q:
            raise ValueError("提問內容不可空白")

        q_low = clean_q.lower()
        all_rows = self.indicator_repo.list_indicators(company=company, year=year)
        scored = sorted(
            ((self._score_row(q_low, r), r) for r in all_rows),
            key=lambda x: (-x[0], -int(x[1].get("year") or 0), x[1]["company_name"]),
        )
        selected_rows = [r for sc, r in scored if sc > 0][:14]
        if not selected_rows:
            selected_rows = [r for _, r in scored[:8]]

        context_items: list[dict] = []
        seen_pdfs: dict[int, tuple[str, str, int]] = {}
        for row in selected_rows:
            ref_id = f"C{len(context_items) + 1}"
            mt = row["metric_type"]
            context_items.append(
                {
                    "ref_id": ref_id,
                    "indicator_id": row["indicator_id"],
                    "report_id": row["report_id"],
                    "company_name": row["company_name"],
                    "year": row["year"],
                    "page_num": row.get("page_num"),
                    "metric_type": mt,
                    "metric_label": METRIC_TYPES.get(mt, mt),
                    "value": row.get("value") or "無",
                    "quote": row.get("evidence") or "",
                    "highlight_term": row.get("value") or "",
                    "has_pdf": bool(row.get("file_path")),
                }
            )
            if row.get("file_path") and row["report_id"] not in seen_pdfs:
                seen_pdfs[row["report_id"]] = (row["file_path"], row["company_name"], row["year"])

        # 若有實體 PDF，額外檢索關鍵詞原文段落（如 SBTi / EUV / UL2799 / RE100）
        pdf_terms = [w for w in re.split(r"[\s,，。？?、]+", clean_q) if len(w) >= 2]
        for kw in ("SBT", "RE100", "RE60", "EUV", "UL2799", "再生能源", "範疇一", "範疇二", "水回收", "廢棄物"):
            if kw.lower() in q_low and kw not in pdf_terms:
                pdf_terms.append(kw)

        for rid, (fp, cname, yr) in list(seen_pdfs.items())[:2]:
            for hit in PDFParserService.search_pdf_snippets(fp, pdf_terms, max_pages=2):
                ref_id = f"C{len(context_items) + 1}"
                context_items.append(
                    {
                        "ref_id": ref_id,
                        "indicator_id": None,
                        "report_id": rid,
                        "company_name": cname,
                        "year": yr,
                        "page_num": hit["page_num"],
                        "metric_type": "pdf_excerpt",
                        "metric_label": "PDF 原文片段",
                        "value": f"p.{hit['page_num']}",
                        "quote": hit["snippet"][:320],
                        "highlight_term": hit["matched_terms"][0] if hit["matched_terms"] else "",
                        "has_pdf": True,
                    }
                )

        # 若問題涉及碳費或排行，補充碳費試算上下文
        if any(k in q_low for k in ("碳費", "排行", "最高", "最多", "台幣", "nt$")):
            comp = self.indicator_repo.comparison_table()
            latest_map: dict[str, dict] = {}
            for r in comp:
                prev = latest_map.get(r["company_name"])
                if not prev or (r["year"], r["report_id"]) > (prev["year"], prev["report_id"]):
                    latest_map[r["company_name"]] = r
            top_em = sorted(latest_map.values(), key=lambda x: x.get("emissions_tonnes") or 0, reverse=True)[:3]
            for r in top_em:
                fee = calc_taiwan_carbon_fee(r.get("emissions_tonnes"), rate_twd=300.0)
                ref_id = f"C{len(context_items) + 1}"
                context_items.append(
                    {
                        "ref_id": ref_id,
                        "indicator_id": None,
                        "report_id": r["report_id"],
                        "company_name": r["company_name"],
                        "year": r["year"],
                        "page_num": r.get("scope_1_2_emissions_page"),
                        "metric_type": "carbon_fee_calc",
                        "metric_label": "台灣碳費試算(一般費率300元)",
                        "value": f"NT$ {fee['fee_twd']:,.0f}",
                        "quote": f"{r['company_name']} 排放 {r['scope_1_2_emissions']}，扣除 2.5 萬噸免徵額後預估年碳費 NT$ {fee['fee_twd']:,.0f}",
                        "highlight_term": r.get("scope_1_2_emissions") or "",
                        "has_pdf": r["company_name"] == "台積電 TSMC" and r["year"] == 2025,
                    }
                )

        mode = "deterministic_fallback"
        raw_res: dict
        if llm_gateway and llm_gateway.ready and not (llm_gateway.quota_monitor.fallback_simulation_mode and llm_gateway.qa_fn is None):
            try:
                raw_res = llm_gateway.answer_esg_question(clean_q, context_items)
                mode = "gemini_rag"
            except (LLMError, Exception):
                raw_res = self._deterministic_answer(clean_q, context_items)
        else:
            raw_res = self._deterministic_answer(clean_q, context_items)

        ref_map = {item["ref_id"]: item for item in context_items}
        answer_text = raw_res.get("answer") or ""

        # Anti-hallucination citation grounding: 只保留真實存在於 context_items 的引用
        valid_ids: list[str] = []
        for cid in raw_res.get("citation_ids") or []:
            if cid in ref_map and cid not in valid_ids:
                valid_ids.append(cid)
        for m in re.findall(r"\[(C\d+)\]", answer_text):
            if m in ref_map and m not in valid_ids:
                valid_ids.append(m)

        # 將回答中的 [C1] 替換為可讀標籤 [公司 年度 p.XX]，並移除偽造的 [C999]
        def _replace_tag(match: re.Match) -> str:
            cid = match.group(1)
            item = ref_map.get(cid)
            if not item:
                return ""
            pstr = f"p.{item['page_num']}" if item.get("page_num") else "—"
            return f"[{item['company_name']} {item['year']} {pstr}]"

        grounded_answer = re.sub(r"\[(C\d+)\]", _replace_tag, answer_text).strip()
        citations = []
        for cid in valid_ids:
            item = ref_map[cid]
            pstr = f"p.{item['page_num']}" if item.get("page_num") else "—"
            citations.append(
                {
                    "ref_id": cid,
                    "tag": f"{item['company_name']} {item['year']} {pstr}",
                    "indicator_id": item["indicator_id"],
                    "report_id": item["report_id"],
                    "company_name": item["company_name"],
                    "year": item["year"],
                    "page_num": item["page_num"],
                    "metric_type": item["metric_type"],
                    "metric_label": item["metric_label"],
                    "value": item["value"],
                    "quote": item["quote"],
                    "highlight_term": item["highlight_term"],
                    "has_pdf": item["has_pdf"],
                }
            )

        self.audit_repo.log_operation(
            operator_code=operator_code,
            role=role,
            action="QA_ASK",
            detail=f"mode={mode}, citations={len(citations)}, q={clean_q[:60]}",
        )
        return {
            "question": clean_q,
            "answer": grounded_answer,
            "mode": mode,
            "citations": citations,
        }
