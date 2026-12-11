"""
Layer 3: Data Management Layer - 檔案儲存存取物件 (FileStorageDAO)
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from foundation.config_manager import UPLOAD_DIR


class FileStorageDAO:
    def __init__(self, upload_dir: str = UPLOAD_DIR) -> None:
        self.upload_dir = upload_dir

    def save_pdf(self, data: bytes, filename: str, file_hash: str) -> str:
        os.makedirs(self.upload_dir, exist_ok=True)
        safe_name = re.sub(r"[^\w.\-]+", "_", filename or "report.pdf")
        file_path = os.path.join(self.upload_dir, f"{file_hash[:12]}_{safe_name}")
        Path(file_path).write_bytes(data)
        return file_path
