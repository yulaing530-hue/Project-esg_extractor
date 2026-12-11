"""Layer 4: ExternalIntegration 套件匯出"""

from external.api_quota_monitor import APIQuotaMonitor
from external.external_llm_gateway import ExternalLLMGateway, LLMError, build_prompt
from external.pdf_parser_service import PDFParserService, PDFValidationError, read_page_text
from external.web_fallback_client import WebFallbackClient

__all__ = [
    "APIQuotaMonitor",
    "ExternalLLMGateway",
    "LLMError",
    "build_prompt",
    "PDFParserService",
    "PDFValidationError",
    "read_page_text",
    "WebFallbackClient",
]
