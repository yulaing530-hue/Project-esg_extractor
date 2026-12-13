"""
Layer 4: Physical Architecture Layer - PDF 解析與驗證服務 (PDFParserService)
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Iterable

import fitz  # PyMuPDF

from foundation.number_utils import DEFAULT_KEYWORDS, DEFAULT_STRONG_KEYWORDS

_ROOT_DIR = Path(__file__).resolve().parents[1]


class PDFValidationError(Exception):
    """PDF 加密、損毀或無文字層。"""


def _resolve_pdf_and_page(pdf_path: str | None, page_num: int | None) -> tuple[str | None, int | None]:
    """支援精簡 PDF 節錄檔的邏輯頁碼對應（例如 102 -> 第 3 頁），並支援專案相對路徑。"""
    if not pdf_path:
        return None, page_num
    p = Path(pdf_path)
    if not p.is_file():
        rel = _ROOT_DIR / pdf_path
        if rel.is_file():
            p = rel
        else:
            return None, page_num

    map_file = p.with_suffix(".pages.json")
    target_page = page_num
    if map_file.is_file() and page_num is not None:
        try:
            page_map = json.loads(map_file.read_text(encoding="utf-8"))
            mapped = page_map.get(str(page_num))
            if mapped is not None:
                return str(p), int(mapped)
            full_pdf = _ROOT_DIR / "2025_TSMC_ESGReport.pdf"
            if full_pdf.is_file():
                return str(full_pdf), int(page_num)
        except Exception:
            pass
    return str(p), target_page


def read_page_text(pdf_path: str | None, page_num: int | None) -> str:
    resolved_path, target_page = _resolve_pdf_and_page(pdf_path, page_num)
    if not resolved_path or not target_page or not os.path.exists(resolved_path):
        return ""
    with fitz.open(resolved_path) as doc:
        if 1 <= target_page <= doc.page_count:
            return doc[target_page - 1].get_text()
    return ""


def render_page_png(
    pdf_path: str | None,
    page_num: int | None,
    highlight_terms: Iterable[str] | None = None,
    zoom: float = 1.6,
) -> bytes | None:
    """將指定頁碼轉為 PNG，並用半透明黃底紅框標出命中之數值或佐證關鍵詞。"""
    resolved_path, target_page = _resolve_pdf_and_page(pdf_path, page_num)
    if not resolved_path or not target_page or not os.path.exists(resolved_path):
        return None
    with fitz.open(resolved_path) as doc:
        if not (1 <= target_page <= doc.page_count):
            return None
        page = doc[target_page - 1]
        for term in highlight_terms or ():
            clean = str(term or "").strip()
            if len(clean) < 2:
                continue
            for rect in page.search_for(clean)[:12]:
                page.draw_rect(
                    rect,
                    color=(0.88, 0.11, 0.28),
                    fill=(0.98, 0.85, 0.25),
                    fill_opacity=0.35,
                    width=1.8,
                    overlay=True,
                )
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        return pix.tobytes("png")


class PDFParserService:
    @staticmethod
    def open_pdf(source: str | bytes, allow_scanned: bool = False) -> fitz.Document:
        try:
            if isinstance(source, (bytes, bytearray)):
                doc = fitz.open(stream=bytes(source), filetype="pdf")
            else:
                if not os.path.exists(source):
                    raise PDFValidationError(f"找不到檔案：{source}")
                doc = fitz.open(source)
        except PDFValidationError:
            raise
        except Exception as e:
            raise PDFValidationError(f"PDF 檔案已損毀或格式不合法：{e}") from e

        if doc.needs_pass or doc.is_encrypted:
            doc.close()
            raise PDFValidationError("PDF 已加密 (需要密碼)，請解除密碼後重新上傳，或改用「公開網頁純文字備援（章程 A7）」。")
        if doc.page_count == 0:
            doc.close()
            raise PDFValidationError("PDF 沒有任何頁面。")
        if not allow_scanned:
            sample = "".join(doc[i].get_text() for i in range(min(doc.page_count, 10)))
            if not sample.strip():
                doc.close()
                raise PDFValidationError("PDF 前 10 頁沒有可擷取的文字層 (可能是掃描檔)，請提供文字版 PDF 或使用純文字備援。")
        return doc

    @staticmethod
    def render_pdf_pages_as_images(
        doc: fitz.Document,
        max_pages: int = 5,
        zoom: float = 1.4,
    ) -> list[dict]:
        """將掃描版 PDF 轉為 PNG bytes 列表供 Gemini Vision 多模態解析。"""
        pages: list[dict] = []
        limit = min(doc.page_count, max(1, int(max_pages)))
        for idx in range(limit):
            pix = doc[idx].get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            pages.append(
                {
                    "page_num": idx + 1,
                    "image_bytes": pix.tobytes("png"),
                    "mime_type": "image/png",
                }
            )
        return pages

    @staticmethod
    def search_pdf_snippets(
        pdf_path: str | None,
        query_terms: Iterable[str],
        max_pages: int = 3,
    ) -> list[dict]:
        """檢索 PDF 中最相關的頁面文字片段，並回傳真實邏輯頁碼。"""
        resolved_path, _ = _resolve_pdf_and_page(pdf_path, 1)
        if not resolved_path or not os.path.exists(resolved_path):
            return []
        p = Path(resolved_path)
        rev_map: dict[int, int] = {}
        map_file = p.with_suffix(".pages.json")
        if map_file.is_file():
            try:
                raw_map = json.loads(map_file.read_text(encoding="utf-8"))
                rev_map = {int(v): int(k) for k, v in raw_map.items()}
            except Exception:
                rev_map = {}

        terms = [t.strip() for t in query_terms if t and len(t.strip()) >= 2]
        hits: list[dict] = []
        with fitz.open(resolved_path) as doc:
            for idx in range(doc.page_count):
                text = doc[idx].get_text()
                matched = [t for t in terms if t.lower() in text.lower()]
                if not matched:
                    continue
                logical_page = rev_map.get(idx + 1, idx + 1)
                clean_txt = " ".join(text.split())
                hits.append(
                    {
                        "page_num": logical_page,
                        "score": len(matched),
                        "matched_terms": matched,
                        "snippet": clean_txt[:900],
                    }
                )
        hits.sort(key=lambda x: (-x["score"], x["page_num"]))
        return hits[:max_pages]

    @staticmethod
    def find_candidate_pages(
        doc: fitz.Document,
        max_pages: int = 25,
        strong_keywords: Iterable[str] | None = None,
        keywords: Iterable[str] | None = None,
    ) -> list[dict]:
        strong = tuple(strong_keywords) if strong_keywords else DEFAULT_STRONG_KEYWORDS
        normal = tuple(keywords) if keywords else DEFAULT_KEYWORDS
        all_kw = tuple(dict.fromkeys((*strong, *normal)))

        pages = []
        for i in range(doc.page_count):
            text = doc[i].get_text()
            if not any(k in text for k in all_kw) or not re.search(r"\d", text):
                continue
            score = sum(3 for k in strong if k in text) + sum(1 for k in all_kw if k in text)
            pages.append({"page_num": i + 1, "text": text, "score": score})
        pages.sort(key=lambda p: (-p["score"], p["page_num"]))
        return pages[:max_pages]
