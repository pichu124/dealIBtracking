"""Nhập file pipeline Excel của phòng IB (sheet 'Master Pipeline').

File có các cột dạng "Deal Stage  (Trạng thái)", "Client Name  (BẢO MẬT)", ...
Mỗi dòng có tên khách hàng thành một deal. Nhập lại cùng file sẽ cập nhật
theo Deal ID (hoặc theo tên khách hàng khi chưa có Deal ID), không tạo trùng.
Dữ liệu chỉ ghi vào file DB trên máy, không đi đâu khác.
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime, timedelta

import pandas as pd

from .checklist_import import _norm, parse_date
from .db import Database

# tên cột đã chuẩn hoá (phần trước dấu ngoặc) → khoá nội bộ
FIELDS: dict[str, tuple[str, ...]] = {
    "product": ("product type", "loai nghiep vu"),
    "sub_product": ("sub product", "chi tiet"),
    "deal_id": ("deal id", "ma deal"),
    "codename": ("project codename", "ten ma"),
    "client": ("client name", "khach hang", "ten khach hang"),
    "sector": ("sector", "nganh"),
    "stage": ("deal stage", "trang thai"),
    "role": ("role", "vai tro"),
    "size": ("deal size", "quy mo"),
    "gross_fee_pct": ("gross fee", "gross fee %"),
    "fee_share": ("fee share", "fee share %", "ty le huong"),
    "est_fee": ("estimated fee", "phi du kien"),
    "md": ("md in charge", "lanh dao pt"),
    "team": ("deal team",),
    "mandate_signed": ("mandate signed", "ngay ky hd"),
    "expected_closing": ("expected closing", "ngay chot dk"),
    "revenue_quarter": ("revenue quarter", "quy ghi nhan"),
    "fees_received": ("fees received", "phi da thu"),
    "risks": ("key risks blockers", "key risks"),
    "conflict": ("conflict check",),
    "source": ("source of deal",),
    "last_updated": ("last updated",),
    "notes": ("notes", "ghi chu"),
    "next": ("next milestone action", "next milestone", "buoc tiep theo"),
}

STAGE_MAP = {
    "1": "Tiếp cận", "origination": "Tiếp cận",
    "2": "Đề xuất", "pitching": "Đề xuất",
    "3": "Ký HĐ tư vấn", "mandated": "Ký HĐ tư vấn",
    "4": "Chuẩn bị hồ sơ/IM", "due diligence": "Chuẩn bị hồ sơ/IM",
    "5": "Tiếp cận NĐT", "execution": "Tiếp cận NĐT",
    "6": "Thẩm định", "signing": "Thẩm định",
    "7": "Đóng", "closed won": "Đóng",
    "8": "Tạm dừng", "on hold": "Tạm dừng",
    "9": "Huỷ", "dead lost": "Huỷ",
}


def _key(col: str) -> str:
    """'Deal Stage  (Trạng thái)' → 'deal stage'."""
    return _norm(re.split(r"[(\n]", str(col))[0])


def map_stage(raw) -> str:
    n = _norm(raw or "")
    if not n:
        return "Tiếp cận"
    m = re.match(r"(\d)\b", n)
    if m and m[1] in STAGE_MAP:
        return STAGE_MAP[m[1]]
    for k, v in STAGE_MAP.items():
        if not k.isdigit() and k in n:
            return v
    return "Tiếp cận"


def _excel_date(v) -> str | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, (int, float)) and 20000 < float(v) < 80000:
        return (date(1899, 12, 30) + timedelta(days=int(v))).isoformat()
    s = str(v).strip()
    if re.fullmatch(r"\d{5}(\.0+)?", s):
        return _excel_date(float(s))
    if isinstance(v, (datetime, pd.Timestamp, date)):
        return parse_date(v)
    return parse_date(s[:10] if re.match(r"\d{4}-\d{2}-\d{2}", s) else s)


def _num(v) -> float | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        return None


def _txt(v) -> str | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = re.sub(r"[ \t]{2,}", " ", str(v)).strip()
    return s or None


def _find_header(raw: pd.DataFrame) -> int | None:
    for i in range(min(len(raw), 15)):
        keys = {_key(c) for c in raw.iloc[i].tolist() if c is not None and str(c) != "nan"}
        if "deal stage" in keys and ("client name" in keys or "product type" in keys):
            return i
    return None


def read_pipeline(data: bytes, filename: str) -> pd.DataFrame:
    """Đọc sheet có cột Deal Stage và Client Name, trả về bảng đã đặt tên cột nội bộ."""
    name = filename.lower()
    if name.endswith((".xlsx", ".xlsm", ".xls")):
        sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, header=None)
        order = sorted(sheets, key=lambda s: 0 if "master" in s.lower() else 1)
        frames = [(sheets[s], _find_header(sheets[s])) for s in order]
    else:
        raw = pd.read_csv(io.BytesIO(data), header=None, sep=None, engine="python",
                          encoding="utf-8-sig")
        frames = [(raw, _find_header(raw))]
    for raw, h in frames:
        if h is None:
            continue
        df = raw.iloc[h + 1:].copy()
        df.columns = [_key(c) for c in raw.iloc[h].tolist()]
        rename = {}
        for field, names in FIELDS.items():
            for c in df.columns:
                if c in names and c not in rename:
                    rename[c] = field
                    break
        df = df.rename(columns=rename)
        df = df.loc[:, [c for c in df.columns if c in FIELDS]]
        df = df.loc[:, ~df.columns.duplicated()]
        return df.reset_index(drop=True)
    raise ValueError("Không thấy sheet có cột 'Deal Stage' và 'Client Name'.")


def to_deals(df: pd.DataFrame) -> list[dict]:
    out = []
    for _, r in df.iterrows():
        g = lambda k: r.get(k) if k in r.index else None  # noqa: E731
        client = _txt(g("client"))
        if not client:
            continue
        product = " – ".join(x for x in (_txt(g("product")), _txt(g("sub_product"))) if x)
        stage_raw = _txt(g("stage"))
        info = [
            ("Giai đoạn trên file", stage_raw),
            ("Vai trò", _txt(g("role"))),
            ("Lãnh đạo phụ trách", _txt(g("md"))),
            ("Đội deal", _txt(g("team"))),
            ("Nguồn deal", _txt(g("source"))),
            ("Conflict check", _txt(g("conflict"))),
            ("Quý ghi nhận DT", _txt(g("revenue_quarter"))),
            ("Cập nhật trên file", _excel_date(g("last_updated"))),
            ("Rủi ro / vướng mắc", _txt(g("risks"))),
            ("Ghi chú", _txt(g("notes"))),
        ]
        notes = "\n".join(f"{k}: {v}" for k, v in info if v)
        stage = map_stage(stage_raw)
        pct = _num(g("gross_fee_pct"))
        share = _num(g("fee_share"))
        out.append({
            "deal_id": _txt(g("deal_id")),
            "name": _txt(g("codename")) or client,
            "client": client,
            "sector": _txt(g("sector")),
            "deal_type": product or None,
            "stage": stage,
            "value_estimate_bn": _num(g("size")),
            "next_step": _txt(g("next")),
            "notes": notes or None,
            "closed_reason": _txt(g("notes")) if stage == "Huỷ" else None,
            "fee": {
                "amount_bn": _num(g("est_fee")),
                "pct": pct * 100 if pct is not None and pct < 1 else pct,
                "share": share,
                "received": _num(g("fees_received")),
            },
            "mandate_signed": _excel_date(g("mandate_signed")),
            "expected_closing": _excel_date(g("expected_closing")),
        })
    return out


FEE_NOTE = "Nhập từ file pipeline"


def import_deals(db: Database, items: list[dict]) -> tuple[int, int]:
    added = updated = 0
    for it in items:
        row = None
        if it["deal_id"]:
            row = db.one("SELECT id, client_id FROM deals WHERE code = ?", [it["deal_id"]])
        if row is None:
            row = db.one("""SELECT d.id, d.client_id FROM deals d JOIN clients c
                            ON c.id = d.client_id WHERE c.name = ?""", [it["client"]])
        vals = {k: it[k] for k in ("name", "deal_type", "stage", "value_estimate_bn",
                                   "next_step", "notes", "closed_reason")}
        if row:
            deal_id = int(row["id"])
            db.update("deals", deal_id, **vals)
            if row["client_id"]:
                db.update("clients", int(row["client_id"]), industry=it["sector"])
            updated += 1
        else:
            c = db.one("SELECT id FROM clients WHERE name = ?", [it["client"]])
            client_id = int(c["id"]) if c else db.insert(
                "clients", name=it["client"], industry=it["sector"])
            code = it["deal_id"] or db.next_deal_code("P")
            deal_id = db.insert("deals", code=code, client_id=client_id, **vals)
            added += 1
        _sync_fee(db, deal_id, it["fee"])
        _sync_milestone(db, deal_id, "Ký hợp đồng tư vấn", None, it["mandate_signed"])
        _sync_milestone(db, deal_id, "Chốt deal (dự kiến)", it["expected_closing"], None)
    return added, updated


def _sync_fee(db: Database, deal_id: int, fee: dict) -> None:
    if fee["amount_bn"] is None and fee["pct"] is None:
        return
    basis = "% quy mô deal"
    if fee["share"] is not None and fee["share"] != 1:
        basis += f"; tỷ lệ hưởng {fee['share'] * 100:.0f}%"
    note = FEE_NOTE + (f"; đã thu {fee['received']:g} tỷ" if fee["received"] else "")
    vals = dict(kind="Phí thành công", amount_bn=fee["amount_bn"], pct=fee["pct"],
                basis=basis, notes=note)
    ex = db.one("SELECT id FROM fee_terms WHERE deal_id = ? AND notes LIKE ?",
                [deal_id, FEE_NOTE + "%"])
    if ex:
        db.update("fee_terms", int(ex["id"]), **vals)
    else:
        db.insert("fee_terms", deal_id=deal_id, **vals)


def _sync_milestone(db: Database, deal_id: int, title: str, due: str | None,
                    done: str | None) -> None:
    if not due and not done:
        return
    ex = db.one("SELECT id FROM milestones WHERE deal_id = ? AND title = ?", [deal_id, title])
    vals = dict(due_on=due or done, done_on=done)
    if ex:
        db.update("milestones", int(ex["id"]), **vals)
    else:
        db.insert("milestones", deal_id=deal_id, title=title, **vals)
