"""
Layer 4: Physical Architecture Layer - 公開網頁純文字備援 (WebFallbackClient)
對應專案章程 A7：當特定 PDF 加密無法解析時，改用公開網頁純文字版進入萃取流程。
"""

from __future__ import annotations


class WebFallbackClient:
    """將貼上的公開網頁純文字切片為標準候選頁結構。"""

    @staticmethod
    def prepare_fallback_pages(raw_text: str, source_url: str = "", chunk_size: int = 4500) -> list[dict]:
        cleaned = (raw_text or "").strip()
        if not cleaned:
            raise ValueError("公開網頁純文字內容不可為空白")
        pages: list[dict] = []
        for idx in range(0, len(cleaned), chunk_size):
            chunk = cleaned[idx : idx + chunk_size]
            pages.append(
                {
                    "page_num": len(pages) + 1,
                    "text": chunk,
                    "score": 10,
                    "source_url": source_url.strip(),
                }
            )
        return pages
