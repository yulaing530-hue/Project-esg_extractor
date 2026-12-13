"""Layer 4: ExternalIntegration 套件匯出"""

from external.api_quota_monitor import APIQuotaMonitor
from external.external_llm_gateway import ExternalLLMGateway, LLMError, build_bill_prompt, build_prompt
from external.firebase_auth_verifier import FirebaseAuthError, FirebaseAuthVerifier
from external.pdf_parser_service import PDFParserService, PDFValidationError, read_page_text, render_page_png
from external.web_fallback_client import WebFallbackClient

__all__ = [
    "APIQuotaMonitor",
    "ExternalLLMGateway",
    "FirebaseAuthVerifier",
    "FirebaseAuthError",
    "LLMError",
    "build_prompt",
    "build_bill_prompt",
    "PDFParserService",
    "PDFValidationError",
    "read_page_text",
    "render_page_png",
    "WebFallbackClient",
]
