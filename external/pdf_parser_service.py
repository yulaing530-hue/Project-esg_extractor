"""
Layer 4: Physical Architecture Layer - PDF 解析與驗證服務 (PDFParserService)
"""

from __future__ import annotations

import os
import re
from typing import Iterable

import fitz  # PyMuPDF

from foundation.number_utils import DEFAULT_KEYWORDS, DEFAULT_STRONG_KEYWORDS


class PDFValidationError(Exception):
    """PDF 加密、損毀或無文字層。"""


def read_page_text(pdf_path: str | None, page_num: int | None) -> str:
    if not pdf_path or not page_num or not os.path.exists(pdf_path):
        return ""
    with fitz.open(pdf_path) as doc:
        if 1 <= page_num <= doc.page_count:
            return doc[page_num - 1].get_text()
    return ""


class PDFParserService:
    @staticmethod
    def open_pdf(source: str | bytes) -> fitz.Document:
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
        sample = "".join(doc[i].get_text() for i in range(min(doc.page_count, 10)))
        if not sample.strip():
            doc.close()
            raise PDFValidationError("PDF 前 10 頁沒有可擷取的文字層 (可能是掃描檔)，請提供文字版 PDF 或使用純文字備援。")
        return doc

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
