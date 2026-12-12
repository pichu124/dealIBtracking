"""Nhập danh mục tài liệu từ CSV/Excel xuất từ Google Sheet theo dõi hồ sơ.

Nhận định dạng cột của sheet "Theo dõi hồ sơ" hiện có:
    Quyển | Mã mục | Tài liệu | File trong bộ mới | Gợi ý của Claude | Việc cần làm |
    Người phụ trách | Hạn | Xong? | Link
và cả dạng gọn hơn (Mã, Tài liệu, Ưu tiên, Trạng thái, Ghi chú, Hạn, Link).
Nhập lại cùng file sẽ cập nhật theo Mã mục, không tạo dòng trùng.
"""
from __future__ import annotations

import io
import re
import unicodedata
from datetime import date, datetime

import pandas as pd

from .db import Database


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s)).lower()
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.replace("đ", "d")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


# tên cột đã chuẩn hoá → trường trong doc_items
ALIASES: dict[str, tuple[str, ...]] = {
    "part": ("quyen", "phan", "nhom", "part"),
    "code": ("ma muc", "ma", "stt", "code"),
    "title": ("tai lieu", "ten tai lieu", "noi dung", "hang muc", "title"),
    "priority": ("uu tien", "muc uu tien", "priority"),
    "status": ("trang thai", "status"),
    "client_note": ("ghi chu khach hang", "ghi chu", "file trong bo moi", "note"),
    "todo": ("viec can lam", "goi y cua claude", "todo"),
    "owner": ("nguoi phu trach", "phu trach", "owner"),
    "due_on": ("han", "han nop", "deadline", "due"),
    "done": ("xong", "da xong", "hoan thanh", "done"),
    "link": ("link", "duong dan", "url"),
}

TRUTHY = {"x", "true", "yes", "y", "1", "co", "xong", "da xong", "ok", "v"}


def map_columns(columns: list[str]) -> dict[str, list[str]]:
    """Trả về {trường: [các cột nguồn theo thứ tự ưu tiên]}."""
    normed = {c: _norm(c) for c in columns}
    out: dict[str, list[str]] = {}
    for field, names in ALIASES.items():
        hits = [c for name in names for c, n in normed.items() if n == name]
        seen: list[str] = []
        for h in hits:
            if h not in seen:
                seen.append(h)
        if seen:
            out[field] = seen
    return out


def parse_date(v) -> str | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, (datetime, pd.Timestamp)):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    s = str(v).strip()
    if not s:
        return None
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})", s)  # "18/12" → năm nay
    if m:
        try:
            return date(date.today().year, int(m[2]), int(m[1])).isoformat()
        except ValueError:
            return None
    return None


def _cell(row: pd.Series, cols: list[str] | None) -> str | None:
    if not cols:
        return None
    parts = []
    for c in cols:
        v = row.get(c)
        if v is None or (isinstance(v, float) and pd.isna(v)):
            continue
        s = str(v).strip()
        if s:
            parts.append(s)
    return " · ".join(parts) if parts else None


def read_table(data: bytes, filename: str) -> pd.DataFrame:
    name = filename.lower()
    if name.endswith((".xlsx", ".xls")):
        return pd.read_excel(io.BytesIO(data), dtype=str)
    for enc in ("utf-8-sig", "utf-16", "cp1258"):
        try:
            return pd.read_csv(io.BytesIO(data), dtype=str, encoding=enc, sep=None,
                               engine="python")
        except (UnicodeDecodeError, pd.errors.ParserError):
            continue
    raise ValueError("Không đọc được file. Hãy xuất từ Google Sheet dạng CSV (UTF-8).")


def to_doc_items(df: pd.DataFrame) -> list[dict]:
    cols = map_columns(list(df.columns))
    if "title" not in cols:
        raise ValueError("Không thấy cột 'Tài liệu' trong file.")
    items = []
    for _, row in df.iterrows():
        title = _cell(row, cols["title"][:1])
        if not title:
            continue
        done_raw = _norm(_cell(row, cols.get("done", [])[:1]) or "")
        done = 1 if done_raw in TRUTHY else 0
        status = _cell(row, cols.get("status", [])[:1])
        if status is None:
            status = "Đã nhận" if done else "Chưa có"
        priority = _cell(row, cols.get("priority", [])[:1])
        items.append({
            "part": _cell(row, cols.get("part", [])[:1]),
            "code": _cell(row, cols.get("code", [])[:1]),
            "title": title,
            "priority": priority.upper() if priority and len(priority) == 1 else priority,
            "status": status,
            "client_note": _cell(row, cols.get("client_note")),
            "todo": _cell(row, cols.get("todo")),
            "owner": _cell(row, cols.get("owner", [])[:1]),
            "due_on": parse_date(_cell(row, cols.get("due_on", [])[:1])),
            "done": done,
            "link": _cell(row, cols.get("link", [])[:1]),
        })
    return items


def import_items(db: Database, deal_id: int, items: list[dict]) -> tuple[int, int]:
    """Ghi vào doc_items. Trả về (số dòng thêm mới, số dòng cập nhật)."""
    added = updated = 0
    for it in items:
        existing = None
        if it.get("code"):
            existing = db.one("SELECT id FROM doc_items WHERE deal_id = ? AND code = ?",
                              [deal_id, it["code"]])
        if existing:
            db.update("doc_items", existing["id"], **it)
            updated += 1
        else:
            db.insert("doc_items", deal_id=deal_id, **it)
            added += 1
    return added, updated
