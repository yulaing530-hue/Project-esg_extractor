"""
Layer 2: Problem Domain Layer - 認證與操作稽核控制器 (AuthController)
封裝密碼登入、Firebase Google 登入、訪客體驗登入、使用者管理與去識別化操作日誌。
"""

from __future__ import annotations

import hashlib
import os
import secrets

from data_access.audit_annotation_repository import AuditAnnotationRepository
from data_access.seed_data import DEFAULT_ACCOUNTS
from foundation.auth_role_helper import (
    ROLE_GUEST,
    ROLE_STUDENT,
    ROLE_SUPERVISOR,
    VALID_ASSIGNABLE_ROLES,
    AuthRoleHelper,
)

ALLOWED_DEMO_USERNAMES = {a["username"] for a in DEFAULT_ACCOUNTS}


class AuthController:
    def __init__(self, audit_repo: AuditAnnotationRepository) -> None:
        self.audit_repo = audit_repo

    @staticmethod
    def get_demo_accounts() -> list[dict]:
        return DEFAULT_ACCOUNTS

    @staticmethod
    def _serialize_user(user: dict, auth_provider: str = "local") -> dict:
        return {
            "user_id": user["user_id"],
            "username": user["username"],
            "role": user["role"],
            "operator_code": user["operator_code"],
            "display_label": user["display_label"],
            "auth_provider": auth_provider,
            "is_guest": user["role"] == ROLE_GUEST,
        }

    def authenticate(self, username: str, password: str) -> dict | None:
        user = self.audit_repo.get_user_by_username(username)
        if user and AuthRoleHelper.verify_password(password, user["password_hash"], user["salt"]):
            self.audit_repo.log_operation(user["operator_code"], user["role"], "LOGIN", "登入系統")
            return self._serialize_user(user, "local")
        return None

    def demo_login(self, username: str) -> dict | None:
        clean_name = (username or "").strip()
        if clean_name not in ALLOWED_DEMO_USERNAMES:
            return None
        user = self.audit_repo.get_user_by_username(clean_name)
        if not user:
            return None
        self.audit_repo.log_operation(user["operator_code"], user["role"], "DEMO_LOGIN", "使用測試帳號快速登入")
        return self._serialize_user(user, "demo")

    def guest_login(self) -> dict:
        op_code = f"GST-{secrets.token_hex(2).upper()}"
        self.audit_repo.log_operation(op_code, ROLE_GUEST, "GUEST_LOGIN", "訪客唯讀體驗登入")
        return {
            "user_id": 0,
            "username": "guest",
            "role": ROLE_GUEST,
            "operator_code": op_code,
            "display_label": f"訪客體驗 ({op_code})",
            "is_guest": True,
            "auth_provider": "guest",
        }

    def firebase_login(self, claims: dict) -> dict | None:
        uid = str(claims.get("uid") or "").strip()
        if not uid:
            return None
        name = str(claims.get("name") or "").strip()
        email = str(claims.get("email") or "").strip().lower()

        uid_hash = hashlib.sha256(uid.encode("utf-8")).hexdigest()[:8]
        username = f"g_{uid_hash}"
        op_code = f"GOOG-{uid_hash[:6].upper()}"

        existing = self.audit_repo.get_user_by_username_any_status(username)
        if existing:
            if not existing.get("is_active"):
                raise PermissionError("此帳號已被管理者停用")
            user = existing
        else:
            admin_emails = {
                e.strip().lower()
                for e in os.environ.get("ESG_ADMIN_EMAILS", "").split(",")
                if e.strip()
            }
            role = ROLE_SUPERVISOR if (email and email in admin_emails) else ROLE_STUDENT
            pw_hash, salt = AuthRoleHelper.hash_password(secrets.token_hex(24))
            label = f"{(name or 'Google 使用者')[:24]} ({op_code})"
            self.audit_repo.create_user(
                username=username,
                password_hash=pw_hash,
                salt=salt,
                role=role,
                operator_code=op_code,
                display_label=label,
            )
            user = self.audit_repo.get_user_by_username_any_status(username)

        if not user:
            return None
        self.audit_repo.log_operation(user["operator_code"], user["role"], "FIREBASE_LOGIN", "Google Firebase 認證登入")
        return self._serialize_user(user, "google")

    def list_users(self) -> list[dict]:
        return self.audit_repo.list_users()

    def update_user(
        self,
        target_user_id: int,
        actor_code: str,
        actor_user_id: int,
        role: str | None = None,
        is_active: bool | None = None,
    ) -> dict:
        target = self.audit_repo.get_user_by_id(target_user_id)
        if not target:
            raise ValueError("找不到指定使用者")
        if target["user_id"] == actor_user_id or target["operator_code"] == "SUP-01":
            if is_active is False or (role is not None and role != target["role"]):
                raise ValueError("不可停用或降權目前登入的管理者與預設 SUP-01 帳號")
        if role is not None and role not in VALID_ASSIGNABLE_ROLES:
            raise ValueError(f"無效的角色類型：{role}")

        self.audit_repo.update_user_role_status(target_user_id, role=role, is_active=is_active)
        updated = self.audit_repo.get_user_by_id(target_user_id)
        self.audit_repo.log_operation(
            operator_code=actor_code,
            role=ROLE_SUPERVISOR,
            action="USER_ADMIN_UPDATE",
            detail=f"target={target['operator_code']}, role={updated['role']}, active={updated['is_active']}",
        )
        return updated

    def log_logout(self, operator_code: str, role: str) -> None:
        self.audit_repo.log_operation(operator_code, role, "LOGOUT", "使用者登出")
