from datetime import date, timedelta

import pytest

from ibtracker.config import UnsafePathError, check_db_outside
from ibtracker.db import Database, create_lead
from ibtracker.seed import seed


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / "t.db")


def test_seed_and_pipeline(db):
    did = seed(db, today=date(2026, 12, 12))
    assert seed(db) == did  # chạy lại không tạo trùng
    p = db.pipeline_summary()
    row = p[p["id"] == did].iloc[0]
    assert row["docs_total"] == 6 and row["docs_done"] == 2
    assert row["investors_active"] == 2


def test_upcoming_includes_overdue_and_skips_done(db):
    today = date(2026, 12, 12)
    did = seed(db, today=today)
    up = db.upcoming(7, today=today)
    titles = set(up["title"])
    assert "Họp khởi động với khách" not in titles          # đã xong
    assert "Nhận tài liệu ưu tiên A" in titles               # quá hạn 1 ngày
    assert up.loc[up["title"] == "Nhận tài liệu ưu tiên A", "overdue"].all()
    assert any(t.startswith("A3 ") for t in titles)          # tài liệu chưa nhận
    assert not any(t.startswith("A1 ") for t in titles)      # tài liệu đã nhận
    assert {"Mốc", "Việc", "Tài liệu", "Câu hỏi", "NĐT"} <= set(up["kind"])
    far = db.upcoming(1, today=today)
    assert "Nhận phần còn lại + trả lời câu hỏi" not in set(far["title"])
    assert did


def test_update_touches_deal_and_rejects_unknown_column(db):
    did = db.insert("deals", code="X1", name="Deal X")
    tid = db.insert("tasks", deal_id=did, title="Việc 1")
    db.update("tasks", tid, done=1, due_on=date(2026, 12, 20))
    assert db.one("SELECT done, due_on FROM tasks WHERE id = ?", [tid]) == \
        {"done": 1, "due_on": "2026-12-20"}
    with pytest.raises(KeyError):
        db.update("tasks", tid, **{"title; DROP TABLE deals": "x"})


def test_delete_deal_cascades(db):
    did = db.insert("deals", code="X2", name="Deal Y")
    db.insert("doc_items", deal_id=did, code="A1", title="Điều lệ")
    db.delete("deals", did)
    assert db.df("SELECT * FROM doc_items").empty


def test_create_lead_no_duplicates(db):
    a = create_lead(db, "abc", "Công ty ABC", "Bán lẻ")
    b = create_lead(db, "ABC", "Công ty ABC")
    assert a == b
    d = db.deal(a)
    assert d["stage"] == "Tiếp cận" and d["client_name"] == "Công ty ABC"
    assert d["code"].startswith(f"L{date.today().year}-")


def test_backup(db, tmp_path):
    seed(db)
    path = db.backup()
    assert path.exists() and path.stat().st_size > 0
    assert Database(path).deals()["code"].tolist() == ["MAU-001"]


def test_db_inside_vnstock_dir_is_refused(tmp_path):
    vn = tmp_path / "Claude vnstock"
    vn.mkdir()
    with pytest.raises(UnsafePathError):
        check_db_outside(vn / "data" / "ib.db", vn)
    check_db_outside(tmp_path / "other" / "ib.db", vn)
    check_db_outside(tmp_path / "ib.db", None)
