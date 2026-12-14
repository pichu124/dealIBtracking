"""Bảng theo dõi thương vụ IB — chạy: streamlit run app.py"""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from ibtracker import (DOC_STATUSES, FEE_KINDS, FEE_STATUSES, INVESTOR_STATUSES,
                       OPEN_STAGES, STAGES)
from ibtracker.checklist_import import import_items, read_table, to_doc_items
from ibtracker.pipeline_import import import_deals, read_pipeline, to_deals
from ibtracker.config import UnsafePathError, load_settings
from ibtracker.db import COLUMNS, Database, create_lead
from ibtracker.screener import (Criteria, WarehouseMissing, apply_criteria,
                                load_universe, save_results)

st.set_page_config(page_title="Thương vụ IB", page_icon="📁", layout="wide")

PAGES = ["Pipeline", "Hồ sơ deal", "Nhà đầu tư", "Hạn sắp tới", "Bộ lọc mid-cap"]


@st.cache_resource
def get_db(path: str) -> Database:
    return Database(path)


try:
    SETTINGS = load_settings()
except UnsafePathError as e:
    st.error(str(e))
    st.stop()
db = get_db(str(SETTINGS.db_path))


# ── tiện ích ────────────────────────────────────────────────────────────────
def to_dates(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    df = df.copy()
    for c in cols:
        if c in df.columns:
            df[c] = pd.to_datetime(df[c], errors="coerce").dt.date
    return df


def _plain(v):
    if isinstance(v, (pd.Timestamp,)):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, bool):
        return int(v)
    if v is not None and not isinstance(v, str) and pd.isna(v):
        return None
    return v


def crud_editor(table: str, deal_id: int | None, df: pd.DataFrame, columns: list[str],
                config: dict, key: str, defaults: dict | None = None,
                required: str | None = None, allow_add: bool = True) -> None:
    """Bảng sửa trực tiếp: sửa ô, thêm dòng ở cuối, xoá dòng; bấm Lưu để ghi."""
    view = df[["id", *columns]].reset_index(drop=True) if not df.empty else \
        pd.DataFrame(columns=["id", *columns])
    allowed = COLUMNS[table]
    st.data_editor(view, column_config={"id": None, **config},
                   num_rows="dynamic" if allow_add else "fixed",
                   width="stretch", hide_index=True, key=key)
    state = st.session_state.get(key, {})
    dirty = any(state.get(k) for k in ("edited_rows", "added_rows", "deleted_rows"))
    if st.button("Lưu thay đổi", key=f"{key}_save", disabled=not dirty, type="primary"):
        for pos, changes in state.get("edited_rows", {}).items():
            row_id = int(view.iloc[int(pos)]["id"])
            vals = {k: _plain(v) for k, v in changes.items() if k in allowed}
            if vals:
                db.update(table, row_id, **vals)
        for new in state.get("added_rows", []):
            vals = {k: _plain(v) for k, v in new.items() if k in allowed}
            if required and not vals.get(required):
                continue
            if deal_id is not None:
                vals["deal_id"] = deal_id
            db.insert(table, **{**(defaults or {}), **vals})
        for pos in state.get("deleted_rows", []):
            db.delete(table, int(view.iloc[int(pos)]["id"]))
        del st.session_state[key]
        st.rerun()


def go_deal(deal_id: int) -> None:
    st.session_state["deal_id"] = int(deal_id)
    st.session_state["nav_target"] = "Hồ sơ deal"
    st.rerun()


DATE = st.column_config.DateColumn(format="DD/MM/YYYY")


# ── thanh bên ───────────────────────────────────────────────────────────────
if "nav_target" in st.session_state:
    st.session_state["page"] = st.session_state.pop("nav_target")

with st.sidebar:
    st.title("Thương vụ IB")
    page = st.radio("Trang", PAGES, key="page", label_visibility="collapsed")
    st.divider()
    st.caption(f"File dữ liệu: `{SETTINGS.db_path}`")
    if st.button("Sao lưu ngay"):
        st.success(f"Đã sao lưu: {db.backup().name}")
    if db.deals().empty and st.button("Tạo deal mẫu để xem thử"):
        from ibtracker.seed import seed
        seed(db)
        st.rerun()


# ── 1. Pipeline ─────────────────────────────────────────────────────────────
def page_pipeline() -> None:
    st.header("Pipeline")
    df = db.pipeline_summary()
    open_df = df[df["stage"].isin(OPEN_STAGES)] if not df.empty else df
    cols = st.columns(len(OPEN_STAGES))
    for col, stage in zip(cols, OPEN_STAGES):
        n = int((open_df["stage"] == stage).sum()) if not open_df.empty else 0
        col.metric(stage, n)

    show_closed = st.toggle("Hiện cả deal tạm dừng, đã đóng hoặc huỷ", value=False)
    view = df if show_closed else open_df
    if view.empty:
        st.info("Chưa có deal nào. Thêm deal ở dưới, hoặc bấm 'Tạo deal mẫu' ở thanh bên.")
    else:
        view = view.assign(
            docs=view["docs_done"].astype(str) + "/" + view["docs_total"].astype(str),
            stage_order=view["stage"].map({s: i for i, s in enumerate(STAGES)}),
        ).sort_values(["stage_order", "priority"])
        ev = st.dataframe(
            to_dates(view, ["next_due"])[[
                "code", "name", "client_name", "stage", "priority", "value_estimate_bn",
                "docs", "investors_active", "next_due", "next_step"]],
            column_config={
                "code": "Mã", "name": "Deal", "client_name": "Khách hàng",
                "stage": "Bước", "priority": "Ưu tiên",
                "value_estimate_bn": st.column_config.NumberColumn("Quy mô (tỷ)", format="%.0f"),
                "docs": "Tài liệu", "investors_active": "NĐT đang theo",
                "next_due": st.column_config.DateColumn("Hạn gần nhất", format="DD/MM/YYYY"),
                "next_step": "Bước tiếp theo",
            },
            hide_index=True, width="stretch", on_select="rerun",
            selection_mode="single-row",
        )
        rows = ev.selection.rows if ev and ev.selection else []
        if rows:
            go_deal(int(view.iloc[rows[0]]["id"]))
        st.caption("Bấm vào một dòng để mở hồ sơ deal.")

    with st.expander("📥 Nhập file pipeline Excel"):
        st.caption("Chọn file pipeline của phòng (sheet 'Master Pipeline'). Mỗi dòng có tên "
                   "khách hàng thành một deal. Nhập lại file mới sẽ cập nhật deal cũ theo "
                   "Deal ID hoặc tên khách hàng, ghi đè bước, quy mô, phí và ghi chú.")
        up = st.file_uploader("File pipeline", type=["xlsx", "xlsm", "csv"],
                              key="pipeline_upload")
        if up is not None:
            try:
                items = to_deals(read_pipeline(up.getvalue(), up.name))
            except ValueError as e:
                st.error(str(e))
                items = []
            if items:
                st.dataframe(pd.DataFrame([{
                    "Mã": i["deal_id"], "Khách hàng": i["client"], "Loại": i["deal_type"],
                    "Bước": i["stage"], "Quy mô (tỷ)": i["value_estimate_bn"],
                    "Phí dự kiến (tỷ)": i["fee"]["amount_bn"]} for i in items]),
                    hide_index=True, width="stretch")
                if st.button(f"Nhập {len(items)} deal vào app", type="primary"):
                    db.backup()
                    added, updated = import_deals(db, items)
                    st.success(f"Đã thêm {added} deal, cập nhật {updated} deal.")
                    st.rerun()

    with st.expander("➕ Thêm deal mới"):
        clients = db.df("SELECT id, name FROM clients ORDER BY name")
        with st.form("new_deal", clear_on_submit=True):
            c1, c2 = st.columns(2)
            name = c1.text_input("Tên deal*")
            code = c2.text_input("Mã deal", value=db.next_deal_code())
            client_opt = ["(khách hàng mới)", *clients["name"].tolist()]
            client_pick = c1.selectbox("Khách hàng", client_opt)
            new_client = c2.text_input("Tên khách hàng mới")
            deal_type = c1.text_input("Loại thương vụ", placeholder="Gọi vốn, M&A, phát hành…")
            stage = c2.selectbox("Bước", OPEN_STAGES)
            value = c1.number_input("Quy mô ước tính (tỷ VND)", min_value=0.0, step=10.0)
            priority = c2.selectbox("Ưu tiên", ["A", "B", "C"], index=1)
            drive = st.text_input("Link thư mục Drive")
            if st.form_submit_button("Tạo deal", type="primary"):
                if not name.strip():
                    st.error("Cần tên deal.")
                    return
                if client_pick == "(khách hàng mới)":
                    client_id = db.insert("clients", name=new_client or name) \
                        if (new_client or name) else None
                else:
                    client_id = int(clients.loc[clients["name"] == client_pick, "id"].iloc[0])
                deal_id = db.insert("deals", code=code, name=name, client_id=client_id,
                                    deal_type=deal_type, stage=stage, priority=priority,
                                    value_estimate_bn=value or None, drive_link=drive)
                go_deal(deal_id)


# ── 2. Hồ sơ deal ───────────────────────────────────────────────────────────
def page_deal() -> None:
    deals = db.deals()
    if deals.empty:
        st.info("Chưa có deal nào.")
        return
    ids = deals["id"].tolist()
    current = st.session_state.get("deal_id", ids[0])
    labels = {r.id: f"{r.code} · {r.name}" for r in deals.itertuples()}
    deal_id = st.selectbox("Deal", ids, index=ids.index(current) if current in ids else 0,
                           format_func=lambda i: labels[i])
    st.session_state["deal_id"] = deal_id
    d = db.deal(deal_id)

    st.header(d["name"])
    st.caption(f"{d['code']} · {d.get('client_name') or 'chưa gắn khách hàng'}"
               f" · cập nhật {d['updated_at']}")
    if d.get("drive_link"):
        st.link_button("Mở thư mục Drive", d["drive_link"])

    with st.form(f"deal_head_{deal_id}"):
        c1, c2, c3, c4 = st.columns(4)
        stage = c1.selectbox("Bước", STAGES, index=STAGES.index(d["stage"])
                             if d["stage"] in STAGES else 0)
        priority = c2.selectbox("Ưu tiên", ["A", "B", "C"],
                                index=["A", "B", "C"].index(d["priority"] or "B"))
        value = c3.number_input("Quy mô (tỷ)", value=float(d["value_estimate_bn"] or 0),
                                step=10.0)
        deal_type = c4.text_input("Loại", value=d["deal_type"] or "")
        next_step = st.text_input("Bước tiếp theo", value=d["next_step"] or "")
        drive = st.text_input("Link Drive", value=d["drive_link"] or "")
        notes = st.text_area("Ghi chú", value=d["notes"] or "", height=80)
        reason = st.text_input("Lý do đóng/huỷ", value=d["closed_reason"] or "") \
            if stage in ("Đóng", "Huỷ") else d["closed_reason"]
        if st.form_submit_button("Lưu thông tin deal"):
            db.update("deals", deal_id, stage=stage, priority=priority,
                      value_estimate_bn=value or None, deal_type=deal_type,
                      next_step=next_step, drive_link=drive, notes=notes,
                      closed_reason=reason)
            st.rerun()

    t_docs, t_q, t_inv, t_time, t_fee, t_imp = st.tabs(
        ["Tài liệu", "Câu hỏi", "Nhà đầu tư", "Mốc & việc", "Phí", "Nhập checklist"])

    with t_docs:
        docs = db.rows("doc_items", deal_id, order="code")
        if not docs.empty:
            done = int(docs["done"].sum())
            st.progress(done / len(docs), text=f"Đã nhận {done}/{len(docs)} mục")
        docs = to_dates(docs, ["due_on"])
        if not docs.empty:
            docs["done"] = docs["done"].astype(bool)
        crud_editor("doc_items", deal_id, docs,
                    ["part", "code", "title", "priority", "status", "done", "due_on",
                     "client_note", "todo", "owner", "link"],
                    {"part": "Phần", "code": "Mã", "title": "Tài liệu",
                     "priority": st.column_config.SelectboxColumn("Ưu tiên",
                                                                  options=["A", "B", "C"]),
                     "status": st.column_config.SelectboxColumn("Trạng thái",
                                                                options=DOC_STATUSES),
                     "done": st.column_config.CheckboxColumn("Xong"),
                     "due_on": st.column_config.DateColumn("Hạn", format="DD/MM/YYYY"),
                     "client_note": "Ghi chú KH", "todo": "Việc cần làm",
                     "owner": "Phụ trách", "link": st.column_config.LinkColumn("Link")},
                    key=f"docs_{deal_id}", defaults={"status": "Chưa có", "done": 0},
                    required="title")

    with t_q:
        qs = to_dates(db.rows("questions", deal_id, order="code"), ["due_on", "answered_on"])
        crud_editor("questions", deal_id, qs,
                    ["code", "question", "answer", "status", "due_on", "answered_on"],
                    {"code": "Mã", "question": "Câu hỏi", "answer": "Trả lời",
                     "status": st.column_config.SelectboxColumn(
                         "Trạng thái", options=["Chờ trả lời", "Đã trả lời", "Cần hỏi lại"]),
                     "due_on": st.column_config.DateColumn("Hạn", format="DD/MM/YYYY"),
                     "answered_on": st.column_config.DateColumn("Ngày trả lời",
                                                                format="DD/MM/YYYY")},
                    key=f"qs_{deal_id}", defaults={"status": "Chờ trả lời"},
                    required="question")

    with t_inv:
        di = to_dates(db.deal_investors(deal_id),
                      ["nda_signed_on", "last_contact_on", "next_action_on"])
        if not di.empty:
            st.dataframe(di["status"].value_counts().rename("Số NĐT"))
        crud_editor("deal_investors", deal_id, di,
                    ["investor_name", "status", "nda_signed_on", "last_contact_on",
                     "next_action", "next_action_on", "notes"],
                    {"investor_name": st.column_config.TextColumn("Nhà đầu tư", disabled=True),
                     "status": st.column_config.SelectboxColumn("Trạng thái",
                                                                options=INVESTOR_STATUSES),
                     "nda_signed_on": st.column_config.DateColumn("Ký NDA",
                                                                  format="DD/MM/YYYY"),
                     "last_contact_on": st.column_config.DateColumn("Liên hệ gần nhất",
                                                                    format="DD/MM/YYYY"),
                     "next_action": "Việc tiếp theo",
                     "next_action_on": st.column_config.DateColumn("Hạn",
                                                                   format="DD/MM/YYYY"),
                     "notes": "Ghi chú"},
                    key=f"di_{deal_id}", allow_add=False)
        st.caption("Thêm nhà đầu tư vào deal bằng ô dưới (dòng mới trong bảng chỉ sửa được "
                   "các cột khác).")
        with st.form(f"add_inv_{deal_id}", clear_on_submit=True):
            known = db.df("SELECT name FROM investors ORDER BY name")["name"].tolist()
            c1, c2, c3 = st.columns([2, 1, 1])
            pick = c1.selectbox("Nhà đầu tư có sẵn", ["(mới)", *known])
            new_name = c1.text_input("Hoặc tên nhà đầu tư mới")
            kind = c2.text_input("Loại", placeholder="Quỹ PE, chiến lược…")
            status = c3.selectbox("Trạng thái", INVESTOR_STATUSES)
            if st.form_submit_button("Thêm vào deal"):
                name = new_name.strip() if pick == "(mới)" else pick
                if name:
                    iid = db.find_or_create_investor(name, kind or None)
                    try:
                        db.insert("deal_investors", deal_id=deal_id, investor_id=iid,
                                  status=status)
                    except Exception:
                        st.warning(f"{name} đã có trong deal này.")
                    st.rerun()

    with t_time:
        st.subheader("Mốc")
        ms = to_dates(db.rows("milestones", deal_id, order="due_on"), ["due_on", "done_on"])
        crud_editor("milestones", deal_id, ms, ["title", "due_on", "done_on", "notes"],
                    {"title": "Mốc", "due_on": st.column_config.DateColumn(
                        "Hạn", format="DD/MM/YYYY"),
                     "done_on": st.column_config.DateColumn("Xong ngày", format="DD/MM/YYYY"),
                     "notes": "Ghi chú"},
                    key=f"ms_{deal_id}", required="title")
        st.subheader("Việc")
        ts = to_dates(db.rows("tasks", deal_id, order="due_on"), ["due_on"])
        if not ts.empty:
            ts["done"] = ts["done"].astype(bool)
        crud_editor("tasks", deal_id, ts, ["title", "owner", "due_on", "done", "notes"],
                    {"title": "Việc", "owner": "Phụ trách",
                     "due_on": st.column_config.DateColumn("Hạn", format="DD/MM/YYYY"),
                     "done": st.column_config.CheckboxColumn("Xong"), "notes": "Ghi chú"},
                    key=f"ts_{deal_id}", defaults={"done": 0}, required="title")

    with t_fee:
        fees = db.rows("fee_terms", deal_id)
        crud_editor("fee_terms", deal_id, fees,
                    ["kind", "amount_bn", "pct", "basis", "status", "notes"],
                    {"kind": st.column_config.SelectboxColumn("Loại phí", options=FEE_KINDS),
                     "amount_bn": st.column_config.NumberColumn("Số tiền (tỷ)", format="%.2f"),
                     "pct": st.column_config.NumberColumn("Tỷ lệ (%)", format="%.2f"),
                     "basis": "Cơ sở tính",
                     "status": st.column_config.SelectboxColumn("Trạng thái",
                                                                options=FEE_STATUSES),
                     "notes": "Ghi chú"},
                    key=f"fee_{deal_id}", defaults={"kind": "Phí khác", "status": "Đề xuất"})

    with t_imp:
        st.write("Xuất Google Sheet theo dõi hồ sơ ra CSV (Tệp → Tải xuống → CSV) "
                 "hoặc Excel, rồi chọn file ở đây. Nhập lại cùng file sẽ cập nhật theo Mã mục.")
        up = st.file_uploader("File CSV/Excel", type=["csv", "xlsx"], key=f"up_{deal_id}")
        if up is not None:
            try:
                items = to_doc_items(read_table(up.getvalue(), up.name))
            except ValueError as e:
                st.error(str(e))
                items = []
            if items:
                st.dataframe(pd.DataFrame(items), hide_index=True, width="stretch")
                if st.button(f"Nhập {len(items)} mục vào deal này", type="primary"):
                    added, updated = import_items(db, deal_id, items)
                    st.success(f"Thêm {added} mục, cập nhật {updated} mục.")


# ── 3. Nhà đầu tư ───────────────────────────────────────────────────────────
def page_investors() -> None:
    st.header("Nhà đầu tư")
    di = db.deal_investors()
    if not di.empty:
        st.subheader("Theo deal")
        pivot = di.pivot_table(index="investor_name", columns="deal_code", values="status",
                               aggfunc="first").fillna("")
        st.dataframe(pivot, width="stretch")
    st.subheader("Danh bạ nhà đầu tư")
    inv = db.df("SELECT * FROM investors ORDER BY name")
    crud_editor("investors", None, inv, ["name", "kind", "contact_name", "contact_email",
                                         "notes"],
                {"name": "Tên", "kind": "Loại", "contact_name": "Người liên hệ",
                 "contact_email": "Email", "notes": "Ghi chú"},
                key="investors", required="name")


# ── 4. Hạn sắp tới ──────────────────────────────────────────────────────────
DONE_ACTION = {
    "Mốc": ("milestones", lambda: {"done_on": date.today().isoformat()}),
    "Việc": ("tasks", lambda: {"done": 1}),
    "Tài liệu": ("doc_items", lambda: {"done": 1, "status": "Đã nhận"}),
    "Câu hỏi": ("questions", lambda: {"answered_on": date.today().isoformat(),
                                      "status": "Đã trả lời"}),
    "NĐT": ("deal_investors", lambda: {"next_action_on": None}),
}


def page_upcoming() -> None:
    st.header("Hạn sắp tới")
    days = st.slider("Số ngày tới", 1, 30, 7)
    up = db.upcoming(days)
    if up.empty:
        st.success("Không có việc nào đến hạn.")
        return
    n_over = int(up["overdue"].sum())
    if n_over:
        st.warning(f"{n_over} mục đã quá hạn.")
    view = to_dates(up, ["due_on"]).assign(done=False)
    edited = st.data_editor(
        view[["done", "overdue", "kind", "deal_code", "title", "due_on"]],
        column_config={"done": st.column_config.CheckboxColumn("Xong"),
                       "overdue": st.column_config.CheckboxColumn("Quá hạn", disabled=True),
                       "kind": "Loại", "deal_code": "Deal", "title": "Nội dung",
                       "due_on": st.column_config.DateColumn("Hạn", format="DD/MM/YYYY")},
        disabled=["kind", "deal_code", "title", "due_on"], hide_index=True,
        width="stretch", key=f"upcoming_{days}")
    picked = view[edited["done"].values]
    if st.button(f"Đánh dấu xong {len(picked)} mục", disabled=picked.empty, type="primary"):
        for r in picked.itertuples():
            table, vals = DONE_ACTION[r.kind]
            db.update(table, int(r.id), **vals())
        st.rerun()


# ── 5. Bộ lọc mid-cap ───────────────────────────────────────────────────────
@st.cache_data(ttl=3600, show_spinner="Đang đọc kho dữ liệu vnstock…")
def cached_universe(warehouse: str) -> pd.DataFrame:
    from pathlib import Path
    return load_universe(Path(warehouse))


def page_screener() -> None:
    st.header("Bộ lọc mid-cap")
    wh = SETTINGS.warehouse_dir
    if wh is None:
        st.info("Chưa khai VNSTOCK_DASHBOARD_DIR trong .env nên chưa lọc được.")
        return
    try:
        uni = cached_universe(str(wh))
    except WarehouseMissing as e:
        st.error(str(e))
        return
    st.caption(f"Đọc {len(uni)} mã từ kho vnstock-dashboard (chỉ đọc). "
               f"Giá mới nhất: {uni['last_date'].max() if not uni.empty else '—'}.")
    if st.button("Đọc lại kho"):
        cached_universe.clear()
        st.rerun()

    c1, c2, c3, c4 = st.columns(4)
    mcap = c1.slider("Vốn hoá (tỷ VND)", 0, 50_000, (1_000, 10_000), step=500)
    roe = c2.number_input("ROE tối thiểu (%)", value=10.0, step=1.0)
    de = c3.number_input("Nợ/Vốn chủ tối đa (lần)", value=2.0, step=0.25)
    liq = c4.number_input("GTGD bình quân 20 phiên tối thiểu (tỷ)", value=1.0, step=0.5)
    c5, c6, c7 = st.columns([1, 2, 1])
    exchanges = c5.multiselect("Sàn", sorted(uni["exchange"].dropna().unique()))
    industries = c6.multiselect("Ngành", sorted(uni["primary_industry"].dropna().unique()))
    use_ff = c7.checkbox("Lọc sở hữu cô đặc")
    ff = c7.number_input("Tự do chuyển nhượng tối đa (%)", value=40.0, step=5.0,
                         disabled=not use_ff)
    crit = Criteria(mcap_min_bn=mcap[0], mcap_max_bn=mcap[1], roe_min=roe, de_max=de,
                    liq_min_bn=liq, freefloat_max=ff if use_ff else None,
                    exchanges=tuple(exchanges), industries=tuple(industries))
    res = apply_criteria(uni, crit)
    st.write(f"**{len(res)} mã** khớp điều kiện.")
    if res.empty:
        return
    res = res.assign(lead=False)
    edited = st.data_editor(
        res[["lead", "score", "ticker", "company_name", "exchange", "primary_industry",
             "mcap_bn", "roe", "debt_to_equity", "pe", "pb", "liq_bn", "freefloat_pct"]],
        column_config={
            "lead": st.column_config.CheckboxColumn("Tạo lead"),
            "score": st.column_config.NumberColumn("Điểm", format="%d"),
            "ticker": "Mã", "company_name": "Công ty", "exchange": "Sàn",
            "primary_industry": "Ngành",
            "mcap_bn": st.column_config.NumberColumn("Vốn hoá (tỷ)", format="%.0f"),
            "roe": st.column_config.NumberColumn("ROE %", format="%.1f"),
            "debt_to_equity": st.column_config.NumberColumn("D/E", format="%.2f"),
            "pe": st.column_config.NumberColumn("P/E", format="%.1f"),
            "pb": st.column_config.NumberColumn("P/B", format="%.2f"),
            "liq_bn": st.column_config.NumberColumn("GTGD 20p (tỷ)", format="%.1f"),
            "freefloat_pct": st.column_config.NumberColumn("Free float %", format="%.0f"),
        },
        disabled=[c for c in res.columns if c != "lead"], hide_index=True,
        width="stretch", key="screener_table")
    picked = res[edited["lead"].values]
    b1, b2 = st.columns(2)
    if b1.button(f"Tạo lead cho {len(picked)} mã", disabled=picked.empty, type="primary"):
        for r in picked.itertuples():
            create_lead(db, r.ticker, r.company_name, r.primary_industry,
                        note=f"Từ bộ lọc mid-cap {date.today():%d/%m/%Y}: vốn hoá "
                             f"{r.mcap_bn:,.0f} tỷ, ROE {r.roe:.1f}%")
        st.success(f"Đã tạo {len(picked)} lead ở bước Tiếp cận.")
    if b2.button("Lưu kết quả lọc"):
        path = save_results(res.drop(columns=["lead"]), SETTINGS.db_path.parent / "screener")
        st.success(f"Đã lưu {path.name}")


{"Pipeline": page_pipeline, "Hồ sơ deal": page_deal, "Nhà đầu tư": page_investors,
 "Hạn sắp tới": page_upcoming, "Bộ lọc mid-cap": page_screener}[page]()
