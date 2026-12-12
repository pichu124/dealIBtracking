"""Lớp dữ liệu SQLite: một file, không cần máy chủ.

Mọi bảng ghi qua `insert`/`update`/`delete` với danh sách cột cho phép, nên tên cột
không bao giờ lấy từ dữ liệu người dùng.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

import pandas as pd

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS clients (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    ticker TEXT,
    industry TEXT,
    contact_name TEXT,
    contact_email TEXT,
    contact_phone TEXT,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS deals (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    client_id INTEGER REFERENCES clients(id) ON DELETE SET NULL,
    deal_type TEXT,
    stage TEXT NOT NULL DEFAULT 'Tiếp cận',
    priority TEXT DEFAULT 'B',
    value_estimate_bn REAL,
    drive_link TEXT,
    next_step TEXT,
    notes TEXT,
    closed_reason TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS fee_terms (
    id INTEGER PRIMARY KEY,
    deal_id INTEGER NOT NULL REFERENCES deals(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    amount_bn REAL,
    pct REAL,
    basis TEXT,
    status TEXT DEFAULT 'Đề xuất',
    notes TEXT
);

CREATE TABLE IF NOT EXISTS investors (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    kind TEXT,
    contact_name TEXT,
    contact_email TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS deal_investors (
    id INTEGER PRIMARY KEY,
    deal_id INTEGER NOT NULL REFERENCES deals(id) ON DELETE CASCADE,
    investor_id INTEGER NOT NULL REFERENCES investors(id) ON DELETE CASCADE,
    status TEXT DEFAULT 'Đã liên hệ',
    nda_signed_on TEXT,
    last_contact_on TEXT,
    next_action TEXT,
    next_action_on TEXT,
    notes TEXT,
    UNIQUE (deal_id, investor_id)
);

CREATE TABLE IF NOT EXISTS milestones (
    id INTEGER PRIMARY KEY,
    deal_id INTEGER NOT NULL REFERENCES deals(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    due_on TEXT,
    done_on TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY,
    deal_id INTEGER NOT NULL REFERENCES deals(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    owner TEXT,
    due_on TEXT,
    done INTEGER NOT NULL DEFAULT 0,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS doc_items (
    id INTEGER PRIMARY KEY,
    deal_id INTEGER NOT NULL REFERENCES deals(id) ON DELETE CASCADE,
    part TEXT,
    code TEXT,
    title TEXT NOT NULL,
    priority TEXT,
    status TEXT DEFAULT 'Chưa có',
    client_note TEXT,
    todo TEXT,
    owner TEXT,
    due_on TEXT,
    done INTEGER NOT NULL DEFAULT 0,
    link TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_doc_items_code
    ON doc_items(deal_id, code) WHERE code IS NOT NULL AND code <> '';

CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY,
    deal_id INTEGER NOT NULL REFERENCES deals(id) ON DELETE CASCADE,
    code TEXT,
    question TEXT NOT NULL,
    answer TEXT,
    status TEXT DEFAULT 'Chờ trả lời',
    due_on TEXT,
    answered_on TEXT
);
"""

COLUMNS: dict[str, tuple[str, ...]] = {
    "clients": ("name", "ticker", "industry", "contact_name", "contact_email",
                "contact_phone", "notes"),
    "deals": ("code", "name", "client_id", "deal_type", "stage", "priority",
              "value_estimate_bn", "drive_link", "next_step", "notes", "closed_reason"),
    "fee_terms": ("deal_id", "kind", "amount_bn", "pct", "basis", "status", "notes"),
    "investors": ("name", "kind", "contact_name", "contact_email", "notes"),
    "deal_investors": ("deal_id", "investor_id", "status", "nda_signed_on",
                       "last_contact_on", "next_action", "next_action_on", "notes"),
    "milestones": ("deal_id", "title", "due_on", "done_on", "notes"),
    "tasks": ("deal_id", "title", "owner", "due_on", "done", "notes"),
    "doc_items": ("deal_id", "part", "code", "title", "priority", "status",
                  "client_note", "todo", "owner", "due_on", "done", "link"),
    "questions": ("deal_id", "code", "question", "answer", "status", "due_on",
                  "answered_on"),
}


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._mem = sqlite3.connect(":memory:") if str(self.path) == ":memory:" else None
        with self.conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def conn(self) -> Iterator[sqlite3.Connection]:
        c = self._mem or sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            if self._mem is None:
                c.close()

    # ── ghi ────────────────────────────────────────────────────────────────
    @staticmethod
    def _clean(table: str, values: dict[str, Any]) -> dict[str, Any]:
        allowed = COLUMNS[table]
        out = {}
        for k, v in values.items():
            if k not in allowed:
                raise KeyError(f"Cột không hợp lệ cho {table}: {k}")
            if isinstance(v, (date, datetime)):
                v = v.isoformat()[:10]
            if isinstance(v, str):
                v = v.strip() or None
            if isinstance(v, float) and pd.isna(v):
                v = None
            out[k] = v
        return out

    def insert(self, table: str, **values: Any) -> int:
        vals = self._clean(table, values)
        cols = ", ".join(vals)
        qs = ", ".join("?" for _ in vals)
        with self.conn() as c:
            cur = c.execute(f"INSERT INTO {table} ({cols}) VALUES ({qs})", list(vals.values()))
            if table != "deals" and "deal_id" in vals:
                self._touch(c, vals["deal_id"])
            return int(cur.lastrowid)

    def update(self, table: str, row_id: int, **values: Any) -> None:
        vals = self._clean(table, values)
        if not vals:
            return
        sets = ", ".join(f"{k} = ?" for k in vals)
        with self.conn() as c:
            c.execute(f"UPDATE {table} SET {sets} WHERE id = ?", [*vals.values(), row_id])
            if table == "deals":
                self._touch(c, row_id)
            else:
                deal_id = self._deal_of(c, table, row_id)
                if deal_id:
                    self._touch(c, deal_id)

    def delete(self, table: str, row_id: int) -> None:
        if table not in COLUMNS:
            raise KeyError(table)
        with self.conn() as c:
            c.execute(f"DELETE FROM {table} WHERE id = ?", [row_id])

    @staticmethod
    def _touch(c: sqlite3.Connection, deal_id: int) -> None:
        c.execute("UPDATE deals SET updated_at = datetime('now', 'localtime') WHERE id = ?",
                  [deal_id])

    @staticmethod
    def _deal_of(c: sqlite3.Connection, table: str, row_id: int) -> int | None:
        if "deal_id" not in COLUMNS.get(table, ()):
            return None
        r = c.execute(f"SELECT deal_id FROM {table} WHERE id = ?", [row_id]).fetchone()
        return int(r[0]) if r else None

    # ── đọc ────────────────────────────────────────────────────────────────
    def df(self, sql: str, params: list | tuple = ()) -> pd.DataFrame:
        with self.conn() as c:
            return pd.read_sql_query(sql, c, params=list(params))

    def one(self, sql: str, params: list | tuple = ()) -> dict | None:
        with self.conn() as c:
            r = c.execute(sql, list(params)).fetchone()
            return dict(r) if r else None

    def deals(self) -> pd.DataFrame:
        return self.df(
            """SELECT d.*, c.name AS client_name, c.ticker AS client_ticker
               FROM deals d LEFT JOIN clients c ON c.id = d.client_id
               ORDER BY d.updated_at DESC"""
        )

    def deal(self, deal_id: int) -> dict | None:
        return self.one(
            """SELECT d.*, c.name AS client_name FROM deals d
               LEFT JOIN clients c ON c.id = d.client_id WHERE d.id = ?""",
            [deal_id],
        )

    def rows(self, table: str, deal_id: int, order: str = "id") -> pd.DataFrame:
        if table not in COLUMNS or order not in ("id", "due_on", "code"):
            raise KeyError(table)
        return self.df(f"SELECT * FROM {table} WHERE deal_id = ? ORDER BY {order}", [deal_id])

    def deal_investors(self, deal_id: int | None = None) -> pd.DataFrame:
        sql = """SELECT di.*, i.name AS investor_name, i.kind AS investor_kind,
                        d.code AS deal_code, d.name AS deal_name
                 FROM deal_investors di
                 JOIN investors i ON i.id = di.investor_id
                 JOIN deals d ON d.id = di.deal_id"""
        if deal_id is not None:
            return self.df(sql + " WHERE di.deal_id = ? ORDER BY i.name", [deal_id])
        return self.df(sql + " ORDER BY i.name, d.code")

    def pipeline_summary(self) -> pd.DataFrame:
        return self.df(
            """SELECT d.id, d.code, d.name, d.stage, d.priority, d.value_estimate_bn,
                      d.next_step, d.updated_at, c.name AS client_name,
                      (SELECT COUNT(*) FROM doc_items x WHERE x.deal_id = d.id) AS docs_total,
                      (SELECT COUNT(*) FROM doc_items x WHERE x.deal_id = d.id AND x.done = 1)
                          AS docs_done,
                      (SELECT COUNT(*) FROM deal_investors x WHERE x.deal_id = d.id
                          AND x.status <> 'Dừng') AS investors_active,
                      (SELECT MIN(due_on) FROM (
                          SELECT due_on FROM milestones m WHERE m.deal_id = d.id
                              AND m.done_on IS NULL AND m.due_on IS NOT NULL
                          UNION ALL
                          SELECT due_on FROM tasks t WHERE t.deal_id = d.id
                              AND t.done = 0 AND t.due_on IS NOT NULL)) AS next_due
               FROM deals d LEFT JOIN clients c ON c.id = d.client_id
               ORDER BY d.priority, d.updated_at DESC"""
        )

    def upcoming(self, days: int = 7, today: date | None = None) -> pd.DataFrame:
        """Mọi việc chưa xong có hạn đến hết `days` ngày tới, kể cả việc đã quá hạn."""
        today = today or date.today()
        until = (today + timedelta(days=days)).isoformat()
        df = self.df(
            """SELECT 'Mốc' AS kind, m.id, m.deal_id, d.code AS deal_code, m.title, m.due_on
                 FROM milestones m JOIN deals d ON d.id = m.deal_id
                WHERE m.done_on IS NULL AND m.due_on IS NOT NULL AND m.due_on <= ?
               UNION ALL
               SELECT 'Việc', t.id, t.deal_id, d.code, t.title, t.due_on
                 FROM tasks t JOIN deals d ON d.id = t.deal_id
                WHERE t.done = 0 AND t.due_on IS NOT NULL AND t.due_on <= ?
               UNION ALL
               SELECT 'Tài liệu', x.id, x.deal_id, d.code,
                      COALESCE(x.code || ' ', '') || x.title, x.due_on
                 FROM doc_items x JOIN deals d ON d.id = x.deal_id
                WHERE x.done = 0 AND x.due_on IS NOT NULL AND x.due_on <= ?
               UNION ALL
               SELECT 'Câu hỏi', q.id, q.deal_id, d.code, q.question, q.due_on
                 FROM questions q JOIN deals d ON d.id = q.deal_id
                WHERE q.answered_on IS NULL AND q.due_on IS NOT NULL AND q.due_on <= ?
               UNION ALL
               SELECT 'NĐT', di.id, di.deal_id, d.code,
                      i.name || ': ' || COALESCE(di.next_action, ''), di.next_action_on
                 FROM deal_investors di JOIN deals d ON d.id = di.deal_id
                 JOIN investors i ON i.id = di.investor_id
                WHERE di.next_action_on IS NOT NULL AND di.next_action_on <= ?
                  AND di.status <> 'Dừng'
               ORDER BY 6""",
            [until] * 5,
        )
        if not df.empty:
            df["overdue"] = df["due_on"] < today.isoformat()
        else:
            df["overdue"] = pd.Series(dtype=bool)
        return df

    def find_or_create_investor(self, name: str, kind: str | None = None) -> int:
        r = self.one("SELECT id FROM investors WHERE name = ?", [name.strip()])
        if r:
            return int(r["id"])
        return self.insert("investors", name=name, kind=kind)

    def next_deal_code(self, prefix: str = "D") -> str:
        year = date.today().year
        n = self.one("SELECT COUNT(*) AS n FROM deals WHERE code LIKE ?", [f"{prefix}{year}-%"])
        return f"{prefix}{year}-{(n['n'] if n else 0) + 1:03d}"

    def backup(self, dest_dir: Path | None = None) -> Path:
        """Chép file DB ra thư mục backups/ cạnh nó (giữ 30 bản mới nhất)."""
        dest_dir = dest_dir or self.path.parent / "backups"
        dest_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = dest_dir / f"{self.path.stem}-{stamp}.db"
        with self.conn() as c:
            bk = sqlite3.connect(dest)
            c.backup(bk)
            bk.close()
        old = sorted(dest_dir.glob(f"{self.path.stem}-*.db"))[:-30]
        for p in old:
            p.unlink(missing_ok=True)
        return dest



def create_lead(db: Database, ticker: str, company_name: str | None,
                industry: str | None = None, note: str | None = None) -> int:
    """Tạo khách hàng + deal ở bước 'Tiếp cận' từ một dòng của bộ lọc. Trả về deal_id.
    Mã đã có deal đang mở thì trả về deal đó, không tạo trùng."""
    ticker = ticker.strip().upper()
    existing = db.one(
        """SELECT d.id FROM deals d JOIN clients c ON c.id = d.client_id
           WHERE c.ticker = ? AND d.stage NOT IN ('Đóng', 'Huỷ')""", [ticker])
    if existing:
        return int(existing["id"])
    client = db.one("SELECT id FROM clients WHERE ticker = ?", [ticker])
    client_id = int(client["id"]) if client else db.insert(
        "clients", name=company_name or ticker, ticker=ticker, industry=industry)
    return db.insert("deals", code=db.next_deal_code("L"), name=f"{ticker} – tiếp cận",
                     client_id=client_id, stage="Tiếp cận", priority="B",
                     deal_type="Chưa xác định", notes=note)
