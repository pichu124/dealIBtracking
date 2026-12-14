"""Cấu hình đọc từ .env ở gốc repo.

Hai đường dẫn duy nhất:
- IB_DB_PATH: file SQLite chứa dữ liệu deal (app ghi vào đây).
- VNSTOCK_DASHBOARD_DIR: repo vnstock-dashboard hoặc thẳng thư mục kho dữ liệu
  (có _meta/, prices/); app CHỈ ĐỌC.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - dotenv là tuỳ chọn khi chạy test
    load_dotenv = None

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = REPO_ROOT / "data" / "ib_deals.db"


class UnsafePathError(RuntimeError):
    """File dữ liệu của app bị đặt bên trong repo vnstock-dashboard."""


@dataclass(frozen=True)
class Settings:
    db_path: Path
    vnstock_dir: Path | None

    @property
    def warehouse_dir(self) -> Path | None:
        if self.vnstock_dir is None:
            return None
        nested = self.vnstock_dir / "data_warehouse"
        # VNSTOCK_DASHBOARD_DIR có thể trỏ vào gốc repo (có data_warehouse/ bên trong)
        # hoặc thẳng vào thư mục kho (có _meta/ và prices/).
        if not nested.exists() and (self.vnstock_dir / "_meta").exists():
            return self.vnstock_dir
        return nested


def _is_inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def check_db_outside(db_path: Path, vnstock_dir: Path | None) -> None:
    """Chặn mọi cấu hình khiến app ghi vào repo vnstock-dashboard."""
    if vnstock_dir is not None and _is_inside(db_path, vnstock_dir):
        raise UnsafePathError(
            f"IB_DB_PATH ({db_path}) nằm trong thư mục vnstock-dashboard ({vnstock_dir}). "
            "App không được ghi vào repo đó; hãy đặt file DB ở thư mục khác."
        )


def load_settings(env_file: Path | None = None) -> Settings:
    if load_dotenv is not None:
        load_dotenv(env_file or REPO_ROOT / ".env", override=False)
    db_raw = os.environ.get("IB_DB_PATH", "").strip()
    vn_raw = os.environ.get("VNSTOCK_DASHBOARD_DIR", "").strip()
    db_path = Path(db_raw).expanduser() if db_raw else DEFAULT_DB
    vnstock_dir = Path(vn_raw).expanduser() if vn_raw else None
    check_db_outside(db_path, vnstock_dir)
    return Settings(db_path=db_path, vnstock_dir=vnstock_dir)
