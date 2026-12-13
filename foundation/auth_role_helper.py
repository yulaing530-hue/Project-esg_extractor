"""
Layer 5: Foundation Layer - 角色權限與 PBKDF2 認證檢核 (AuthRoleHelper)
對應 Use Case Diagram 四類使用者角色與去識別化操作代碼。
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

ROLE_STUDENT = "student"
ROLE_RESEARCHER = "researcher"
ROLE_ENGINEER = "engineer"
ROLE_SUPERVISOR = "supervisor"
ROLE_GUEST = "guest"

VALID_ASSIGNABLE_ROLES = (ROLE_STUDENT, ROLE_RESEARCHER, ROLE_ENGINEER, ROLE_SUPERVISOR)

ROLE_LABELS: dict[str, str] = {
    ROLE_STUDENT: "學生",
    ROLE_RESEARCHER: "研究人員",
    ROLE_ENGINEER: "演算法工程師",
    ROLE_SUPERVISOR: "指導教授／管理者",
    ROLE_GUEST: "訪客（唯讀體驗）",
}

ROLE_PERMISSIONS: dict[str, set[str]] = {
    ROLE_STUDENT: {"ESG-01", "ESG-02", "ESG-03", "ESG-04", "ESG-06"},
    ROLE_RESEARCHER: {"ESG-01", "ESG-02", "ESG-03", "ESG-04", "ESG-06"},
    ROLE_ENGINEER: {"ESG-01", "ESG-05", "MANAGE_RULES"},
    ROLE_SUPERVISOR: {"ESG-01", "ESG-03", "ESG-04", "ESG-07", "VIEW_LOGS"},
    ROLE_GUEST: {"ESG-01", "ESG-03"},
}


class AuthRoleHelper:
    """提供 PBKDF2-HMAC-SHA256 密碼雜湊驗證與 RBAC 權限檢核。"""

    ITERATIONS = 120_000

    @classmethod
    def hash_password(cls, password: str, salt: str | None = None) -> tuple[str, str]:
        salt = salt or secrets.token_hex(16)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), cls.ITERATIONS)
        return dk.hex(), salt

    @classmethod
    def verify_password(cls, password: str, password_hash: str, salt: str) -> bool:
        if not password or not password_hash or not salt:
            return False
        computed, _ = cls.hash_password(password, salt)
        return hmac.compare_digest(computed, password_hash)

    @staticmethod
    def has_permission(role: str, permission: str) -> bool:
        return permission in ROLE_PERMISSIONS.get(role, set())

    @staticmethod
    def role_label(role: str) -> str:
        return ROLE_LABELS.get(role, role)
