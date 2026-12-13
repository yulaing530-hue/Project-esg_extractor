"""
Layer 2: Problem Domain Layer - 台灣碳費沙盤、漂綠稽核與單據碳盤查控制器 (CarbonAuditController)
"""

from __future__ import annotations

import hashlib
import html
from pathlib import Path
from typing import Iterable

from data_access.audit_annotation_repository import AuditAnnotationRepository
from data_access.bill_repository import BillRepository
from data_access.file_storage_dao import FileStorageDAO
from data_access.indicator_repository import IndicatorRepository
from data_access.report_repository import ReportRepository
from external.external_llm_gateway import ExternalLLMGateway
from external.pdf_parser_service import PDFParserService
from foundation.carbon_rules import (
    BILL_TYPES,
    CARBON_FEE_PLAN_LABELS,
    CARBON_FEE_RATES,
    CARBON_FEE_THRESHOLD_TONNES,
    calc_bill_carbon_kg,
    calc_taiwan_carbon_fee,
    evaluate_greenwashing_flags,
)
from foundation.export_formatter import rows_to_csv_bytes
from foundation.number_utils import NONE_VALUE


class CarbonAuditController:
    def __init__(
        self,
        report_repo: ReportRepository,
        indicator_repo: IndicatorRepository,
        audit_repo: AuditAnnotationRepository,
        bill_repo: BillRepository,
        file_dao: FileStorageDAO | None = None,
    ) -> None:
        self.report_repo = report_repo
        self.indicator_repo = indicator_repo
        self.audit_repo = audit_repo
        self.bill_repo = bill_repo
        self.file_dao = file_dao

    @staticmethod
    def _latest_company_rows(rows: list[dict]) -> list[dict]:
        """每家企業僅保留最新年度報告，避免多年度資料造成碳費與清單重複計算。"""
        latest: dict[str, dict] = {}
        for r in rows:
            cname = r["company_name"]
            prev = latest.get(cname)
            if not prev or (int(r.get("year") or 0), int(r.get("report_id") or 0)) > (
                int(prev.get("year") or 0),
                int(prev.get("report_id") or 0),
            ):
                latest[cname] = r
        return list(latest.values())

    # ---------- 2026 台灣碳費衝擊 + RE100 供應鏈淘汰沙盤 ----------
    def simulate_carbon_fee(
        self,
        rate_twd: float = 300.0,
        plan: str = "general",
        min_re_pct: float = 20.0,
        sectors: Iterable[str] | None = None,
    ) -> dict:
        eff_rate = float(rate_twd) if rate_twd and rate_twd > 0 else CARBON_FEE_RATES.get(plan, 300.0)
        if plan in CARBON_FEE_RATES and rate_twd is None:
            eff_rate = CARBON_FEE_RATES[plan]
        rows = self._latest_company_rows(self.indicator_repo.comparison_table())
        sector_set = set(sectors) if sectors else None
        if sector_set:
            rows = [r for r in rows if r.get("sector") in sector_set]

        items: list[dict] = []
        total_fee_twd = 0.0
        total_savings_twd = 0.0
        at_risk_count = 0

        for r in rows:
            em = r.get("emissions_tonnes")
            re_pct = r.get("renewable_pct")
            fee_info = calc_taiwan_carbon_fee(em, rate_twd=eff_rate, threshold_tonnes=CARBON_FEE_THRESHOLD_TONNES)
            re100_pass = (re_pct is not None) and (re_pct >= float(min_re_pct))
            if not re100_pass:
                at_risk_count += 1
            total_fee_twd += fee_info["fee_twd"]
            total_savings_twd += fee_info["savings_vs_general_twd"]
            items.append(
                {
                    **r,
                    **fee_info,
                    "re100_pass": re100_pass,
                    "re_gap_pct": round(max(0.0, float(min_re_pct) - (re_pct or 0.0)), 1),
                }
            )

        items.sort(key=lambda x: x["fee_twd"], reverse=True)
        return {
            "rate_twd": eff_rate,
            "plan": plan,
            "plan_label": CARBON_FEE_PLAN_LABELS.get(plan, f"自訂費率 (NT${eff_rate:.0f}/噸)"),
            "threshold_tonnes": CARBON_FEE_THRESHOLD_TONNES,
            "min_re_pct": float(min_re_pct),
            "companies_count": len(items),
            "total_fee_twd": round(total_fee_twd, 0),
            "total_savings_twd": round(total_savings_twd, 0),
            "re100_at_risk_count": at_risk_count,
            "items": items,
        }

    # ---------- 漂綠偵測與跨年度基準年比對 ----------
    def get_greenwashing_report(self) -> dict:
        comp_rows = self._latest_company_rows(self.indicator_repo.comparison_table())
        all_ind = self.indicator_repo.list_indicators()

        # 依次產業算平均
        sec_acc: dict[str, dict[str, list[float]]] = {}
        for r in comp_rows:
            sec = r.get("sector") or "半導體產業"
            bucket = sec_acc.setdefault(sec, {"emissions_tonnes": [], "water_pct": [], "renewable_pct": []})
            if r.get("emissions_tonnes") is not None:
                bucket["emissions_tonnes"].append(r["emissions_tonnes"])
            if r.get("water_pct") is not None:
                bucket["water_pct"].append(r["water_pct"])
            if r.get("renewable_pct") is not None:
                bucket["renewable_pct"].append(r["renewable_pct"])

        sector_avgs: dict[str, dict[str, float]] = {}
        for sec, b in sec_acc.items():
            sector_avgs[sec] = {
                k: (sum(vals) / len(vals) if vals else 0.0)
                for k, vals in b.items()
            }

        # 按公司彙整各年報告以偵測 YoY / 重編落差
        company_years: dict[str, dict[int, dict]] = {}
        for ind in all_ind:
            if ind.get("metric_type") != "scope_1_2_emissions":
                continue
            cname = ind["company_name"]
            yr = int(ind.get("year") or 0)
            rid = int(ind.get("report_id") or 0)
            company_years.setdefault(cname, {})[rid] = {
                "year": yr,
                "scope_1_2_emissions": ind.get("value"),
            }

        results: list[dict] = []
        high_cnt = 0
        med_cnt = 0
        clean_cnt = 0

        for r in comp_rows:
            yoy_list = sorted(company_years.get(r["company_name"], {}).values(), key=lambda x: int(x.get("year") or 0))
            flags = evaluate_greenwashing_flags(r, sector_avgs, yoy_rows=yoy_list)
            yoy_summary = None
            if len(yoy_list) >= 2:
                from foundation.number_utils import to_tonnes

                prev_t = to_tonnes(yoy_list[-2].get("scope_1_2_emissions"))
                cur_t = to_tonnes(yoy_list[-1].get("scope_1_2_emissions"))
                if prev_t and cur_t is not None and prev_t > 0:
                    yoy_summary = {
                        "prior_year": yoy_list[-2]["year"],
                        "prior_emissions_tonnes": prev_t,
                        "current_year": yoy_list[-1]["year"],
                        "current_emissions_tonnes": cur_t,
                        "yoy_change_pct": round(((cur_t - prev_t) / prev_t) * 100.0, 1),
                    }
            severities = {f["severity"] for f in flags}
            if "HIGH" in severities:
                risk_level = "HIGH"
                high_cnt += 1
            elif "MEDIUM" in severities:
                risk_level = "MEDIUM"
                med_cnt += 1
            else:
                risk_level = "LOW"
                clean_cnt += 1
            results.append(
                {
                    "company_name": r["company_name"],
                    "sector": r["sector"],
                    "year": r["year"],
                    "emissions_tonnes": r.get("emissions_tonnes"),
                    "renewable_pct": r.get("renewable_pct"),
                    "water_pct": r.get("water_pct"),
                    "risk_level": risk_level,
                    "flag_count": len(flags),
                    "flags": flags,
                    "yoy_summary": yoy_summary,
                }
            )

        results.sort(key=lambda x: ({"HIGH": 0, "MEDIUM": 1, "LOW": 2}[x["risk_level"]], -x["flag_count"]))
        return {
            "summary": {
                "total": len(results),
                "high_risk": high_cnt,
                "medium_risk": med_cnt,
                "low_risk": clean_cnt,
            },
            "items": results,
        }

    # ---------- 路線 2-2：多模態單據碳盤查與報銷稽核 ----------
    def ingest_bill(
        self,
        org_unit: str,
        bill_type: str | None = None,
        file_bytes: bytes | None = None,
        filename: str = "",
        mime_type: str = "",
        manual_data: dict | None = None,
        factor_year: str = "2024",
        uploaded_by: str = "STU-01",
        llm_gateway: ExternalLLMGateway | None = None,
    ) -> dict:
        org = (org_unit or "").strip()
        if not org:
            raise ValueError("組織或實驗室單位名稱不可空白")

        file_hash = hashlib.sha256(file_bytes).hexdigest() if file_bytes else ""
        extracted: dict = dict(manual_data or {})
        saved_file_path = ""
        saved_mime = ""

        if file_bytes and not manual_data:
            if llm_gateway is None:
                raise ValueError("缺少多模態辨識閘道器")
            img_bytes = file_bytes
            img_mime = mime_type or "image/png"
            if "pdf" in img_mime.lower() or filename.lower().endswith(".pdf"):
                doc = PDFParserService.open_pdf(file_bytes, allow_scanned=True)
                try:
                    imgs = PDFParserService.render_pdf_pages_as_images(doc, max_pages=1, zoom=1.5)
                    if not imgs:
                        raise ValueError("PDF 無任何頁面可供辨識")
                    img_bytes = imgs[0]["image_bytes"]
                    img_mime = "image/png"
                finally:
                    doc.close()
            extracted = llm_gateway.extract_bill_from_image(img_bytes, mime_type=img_mime)
            if self.file_dao is not None:
                ext_name = filename if not filename.lower().endswith(".pdf") else f"{Path(filename).stem}.png"
                saved_file_path = self.file_dao.save_bill_file(img_bytes, ext_name, file_hash)
                saved_mime = img_mime

        eff_type = (bill_type or extracted.get("bill_type") or "electricity").strip()
        if eff_type not in BILL_TYPES:
            eff_type = "electricity"
        vendor = str(extracted.get("vendor") or BILL_TYPES[eff_type]["label"]).strip()
        invoice_no = str(extracted.get("invoice_no") or NONE_VALUE).strip()
        account_no = str(extracted.get("account_no") or "").strip()
        billing_period = str(extracted.get("billing_period") or "2026-10").strip()
        usage_amount = float(extracted.get("usage_amount") or 0.0)
        amount_twd = float(extracted.get("amount_twd") or 0.0)
        evidence = str(extracted.get("evidence") or "").strip()

        if usage_amount <= 0:
            raise ValueError("單據用量數值必須大於 0")

        calc = calc_bill_carbon_kg(eff_type, usage_amount, factor_year=factor_year)

        # 報銷與碳排異常稽核
        flags: list[str] = []
        audit_status = "OK"

        dups = self.bill_repo.find_by_invoice_no(invoice_no)
        if dups:
            flags.append(f"DUPLICATE_INVOICE: 與 #{dups[0]['bill_id']} 重複發票號碼 {invoice_no}")
            audit_status = "FLAGGED"

        hist_avg = self.bill_repo.get_avg_usage(org, eff_type)
        if hist_avg and hist_avg > 0 and usage_amount >= hist_avg * 2.2:
            ratio = usage_amount / hist_avg
            flags.append(f"USAGE_SPIKE: 用量高於同單位歷史均值 {ratio:.1f}x")
            if audit_status == "OK":
                audit_status = "WARNING"

        if eff_type == "electricity" and amount_twd > 0 and usage_amount > 0:
            unit_price = amount_twd / usage_amount
            if unit_price > 15.0 or unit_price < 1.2:
                flags.append(f"AMOUNT_MISMATCH: 平均每度電費 NT$ {unit_price:.2f} 異常")
                if audit_status == "OK":
                    audit_status = "WARNING"

        review_status = "PENDING" if audit_status in ("FLAGGED", "WARNING") else "NONE"
        bill_id = self.bill_repo.insert_bill(
            org_unit=org,
            bill_type=eff_type,
            vendor=vendor,
            invoice_no=invoice_no,
            account_no=account_no,
            billing_period=billing_period,
            usage_amount=usage_amount,
            usage_unit=calc["usage_unit"],
            amount_twd=amount_twd,
            emission_factor=calc["emission_factor"],
            co2e_kg=calc["co2e_kg"],
            scope_label=calc["scope_label"],
            audit_flags="；".join(flags),
            audit_status=audit_status,
            source_filename=filename,
            file_hash=file_hash,
            raw_evidence=evidence,
            uploaded_by=uploaded_by,
            file_path=saved_file_path,
            file_mime=saved_mime,
            review_status=review_status,
        )
        self.audit_repo.log_operation(
            operator_code=uploaded_by,
            role="extractor",
            action="BILL_CARBON_INGEST",
            detail=f"bill_id={bill_id}, org={org}, type={eff_type}, co2e_kg={calc['co2e_kg']}, status={audit_status}",
        )
        return {
            "bill_id": bill_id,
            "org_unit": org,
            "bill_type": eff_type,
            "bill_label": calc["bill_label"],
            "vendor": vendor,
            "invoice_no": invoice_no,
            "billing_period": billing_period,
            "usage_amount": usage_amount,
            "usage_unit": calc["usage_unit"],
            "amount_twd": amount_twd,
            "emission_factor": calc["emission_factor"],
            "co2e_kg": calc["co2e_kg"],
            "scope_label": calc["scope_label"],
            "audit_status": audit_status,
            "review_status": review_status,
            "has_image": bool(saved_file_path),
            "audit_flags": "；".join(flags),
        }

    def get_bill_preview_image(self, bill_id: int) -> tuple[bytes, str] | None:
        bill = self.bill_repo.get_bill(bill_id)
        if not bill:
            return None
        fp = bill.get("file_path") or ""
        if fp:
            safe_path = self.file_dao.resolve_safe_path(fp) if self.file_dao else (Path(fp) if Path(fp).is_file() else None)
            if safe_path and safe_path.is_file():
                return safe_path.read_bytes(), (bill.get("file_mime") or "image/png")

        # 示範／手動單據：動態產生電子憑證 SVG 預覽圖
        status = bill.get("audit_status") or "OK"
        stamp_map = {
            "FLAGGED": ("重複／違規攔截", "#BE123C", "#FFF1F2"),
            "WARNING": ("用量異常警示", "#B45309", "#FFFBEB"),
            "REJECTED": ("主管已退件", "#BE123C", "#FFF1F2"),
            "APPROVED": ("主管已核准", "#0F766E", "#F0FDFA"),
            "OK": ("稽核通過", "#0F766E", "#F0FDFA"),
        }
        stamp_txt, stamp_fg, stamp_bg = stamp_map.get(status, ("電子憑證", "#334155", "#F8FAFC"))
        btype_label = BILL_TYPES.get(bill.get("bill_type"), {}).get("label", bill.get("bill_type", ""))
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="760" height="440" viewBox="0 0 760 440">
  <rect width="760" height="440" rx="12" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="2"/>
  <rect x="0" y="0" width="760" height="64" rx="12" fill="#0F766E"/>
  <text x="28" y="40" font-family="sans-serif" font-size="20" font-weight="bold" fill="#FFFFFF">電子單據碳盤查憑證 #{bill['bill_id']} · {html.escape(str(btype_label))}</text>
  <rect x="560" y="84" width="172" height="36" rx="6" fill="{stamp_bg}" stroke="{stamp_fg}" stroke-width="1.5"/>
  <text x="646" y="108" text-anchor="middle" font-family="sans-serif" font-size="14" font-weight="bold" fill="{stamp_fg}">{html.escape(stamp_txt)}</text>
  <text x="28" y="106" font-family="sans-serif" font-size="15" font-weight="bold" fill="#0F172A">單位：{html.escape(str(bill.get('org_unit') or ''))}</text>
  <text x="28" y="138" font-family="sans-serif" font-size="14" fill="#475569">開立廠商：{html.escape(str(bill.get('vendor') or ''))} ｜ 計費期間：{html.escape(str(bill.get('billing_period') or ''))}</text>
  <text x="28" y="168" font-family="monospace" font-size="14" fill="#334155">發票／流水號：{html.escape(str(bill.get('invoice_no') or ''))} ｜ 帳號／電水號：{html.escape(str(bill.get('account_no') or '—'))}</text>
  <line x1="28" y1="192" x2="732" y2="192" stroke="#E2E8F0" stroke-width="1.5"/>
  <rect x="28" y="212" width="220" height="90" rx="8" fill="#F8FAFC" stroke="#E2E8F0"/>
  <text x="44" y="242" font-family="sans-serif" font-size="12" fill="#64748B">活動數據用量</text>
  <text x="44" y="278" font-family="monospace" font-size="22" font-weight="bold" fill="#0F172A">{bill.get('usage_amount')} {html.escape(str(bill.get('usage_unit') or ''))}</text>
  <rect x="270" y="212" width="220" height="90" rx="8" fill="#F0FDFA" stroke="#99F6E4"/>
  <text x="286" y="242" font-family="sans-serif" font-size="12" fill="#0F766E">換算碳排 ({html.escape(str(bill.get('scope_label') or ''))})</text>
  <text x="286" y="278" font-family="monospace" font-size="22" font-weight="bold" fill="#0F766E">{bill.get('co2e_kg')} kg</text>
  <rect x="512" y="212" width="220" height="90" rx="8" fill="#F8FAFC" stroke="#E2E8F0"/>
  <text x="528" y="242" font-family="sans-serif" font-size="12" fill="#64748B">報銷金額 (係數 {bill.get('emission_factor')})</text>
  <text x="528" y="278" font-family="monospace" font-size="22" font-weight="bold" fill="#0F172A">NT$ {int(bill.get('amount_twd') or 0):,}</text>
  <text x="28" y="340" font-family="sans-serif" font-size="13" fill="#334155">佐證摘錄：{html.escape(str(bill.get('raw_evidence') or '手動／示範建單')[:75])}</text>
  <text x="28" y="372" font-family="sans-serif" font-size="13" fill="#BE123C">稽核警示：{html.escape(str(bill.get('audit_flags') or '無異常')[:75])}</text>
  <text x="28" y="410" font-family="monospace" font-size="11" fill="#64748B">登錄者：{html.escape(str(bill.get('uploaded_by') or ''))} ｜ 覆核：{html.escape(str(bill.get('reviewed_by') or '—'))} {html.escape(str(bill.get('review_note') or ''))}</text>
</svg>"""
        return svg.encode("utf-8"), "image/svg+xml; charset=utf-8"

    def review_bill(self, bill_id: int, decision: str, reviewer_code: str, role: str, note: str = "") -> dict | None:
        clean = (decision or "").strip().upper()
        if clean not in ("APPROVED", "REJECTED"):
            raise ValueError("覆核決定必須為 APPROVED 或 REJECTED")
        bill = self.bill_repo.get_bill(bill_id)
        if not bill:
            return None
        self.bill_repo.review_bill(bill_id, clean, reviewer_code, note=note.strip())
        self.audit_repo.log_operation(
            operator_code=reviewer_code,
            role=role,
            action="BILL_REVIEW",
            detail=f"bill_id={bill_id}, decision={clean}, note={note.strip()}",
        )
        return self.bill_repo.get_bill(bill_id)

    def list_bills(
        self,
        org_unit: str | None = None,
        bill_type: str | None = None,
        audit_status: str | None = None,
    ) -> dict:
        items = self.bill_repo.list_bills(org_unit=org_unit, bill_type=bill_type, audit_status=audit_status)
        summary = self.bill_repo.get_summary()
        return {"summary": summary, "items": items}

    def delete_bill(self, bill_id: int, operator_code: str, role: str) -> bool:
        ok = self.bill_repo.delete_bill(bill_id)
        if ok:
            self.audit_repo.log_operation(
                operator_code=operator_code,
                role=role,
                action="BILL_DELETE",
                detail=f"bill_id={bill_id}",
            )
        return ok

    def export_iso14064_csv(self, operator_code: str, role: str) -> bytes:
        rows = self.bill_repo.list_bills()
        formatted = [
            {
                "清冊編號": f"ISO-{r['bill_id']}",
                "組織／實驗室單位": r["org_unit"],
                "排放範疇": r["scope_label"],
                "單據類別": BILL_TYPES.get(r["bill_type"], {}).get("label", r["bill_type"]),
                "開立廠商": r["vendor"],
                "發票／流水號": r["invoice_no"],
                "計費期間": r["billing_period"],
                "活動數據": r["usage_amount"],
                "活動單位": r["usage_unit"],
                "排放係數(kgCO2e/單位)": r["emission_factor"],
                "排放量(kgCO2e)": r["co2e_kg"],
                "金額(NTD)": r["amount_twd"],
                "稽核狀態": r["audit_status"],
                "稽核異常說明": r["audit_flags"] or "",
            }
            for r in rows
        ]
        self.audit_repo.log_operation(
            operator_code=operator_code,
            role=role,
            action="ISO14064_EXPORT",
            detail=f"count={len(formatted)}",
        )
        return rows_to_csv_bytes(formatted)
