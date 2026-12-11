"""
Layer 2: Problem Domain Layer - 認證與操作稽核控制器 (AuthController)
封裝登入驗證、Demo 測試帳號查詢與去識別化操作日誌，避免 Presentation 直接相依 DataAccess。
"""

from __future__ import annotations

from data_access.audit_annotation_repository import AuditAnnotationRepository
from data_access.seed_data import DEFAULT_ACCOUNTS
from foundation.auth_role_helper import AuthRoleHelper


class AuthController:
    def __init__(self, audit_repo: AuditAnnotationRepository) -> None:
        self.audit_repo = audit_repo

    @staticmethod
    def get_demo_accounts() -> list[dict]:
        return DEFAULT_ACCOUNTS

    def authenticate(self, username: str, password: str) -> dict | None:
        user = self.audit_repo.get_user_by_username(username)
        if user and AuthRoleHelper.verify_password(password, user["password_hash"], user["salt"]):
            self.audit_repo.log_operation(user["operator_code"], user["role"], "LOGIN", "登入系統")
            return {
                "user_id": user["user_id"],
                "username": user["username"],
                "role": user["role"],
                "operator_code": user["operator_code"],
                "display_label": user["display_label"],
            }
        return None

    def demo_login(self, username: str) -> dict | None:
        user = self.audit_repo.get_user_by_username(username)
        if not user:
            return None
        self.audit_repo.log_operation(user["operator_code"], user["role"], "DEMO_LOGIN", "使用測試帳號快速登入")
        return {
            "user_id": user["user_id"],
            "username": user["username"],
            "role": user["role"],
            "operator_code": user["operator_code"],
            "display_label": user["display_label"],
        }

    def log_logout(self, operator_code: str, role: str) -> None:
        self.audit_repo.log_operation(operator_code, role, "LOGOUT", "使用者登出")
