from ibtracker.checklist_import import (import_items, map_columns, parse_date,
                                        read_table, to_doc_items)
from ibtracker.db import Database

PDR_CSV = (
    "Quyển,Mã mục,Tài liệu,File trong bộ mới,Gợi ý của Claude,Việc cần làm,"
    "Người phụ trách,Hạn,Xong?,Link\n"
    "1,A1,Giấy chứng nhận ĐKDN,gcn.pdf,,Kiểm tra bản mới nhất,Anh,11/12/2026,TRUE,"
    "https://drive.google.com/x\n"
    "1,A2,BCTC 3 năm,,Cần bản kiểm toán,,Chị B,18/12/2026,FALSE,\n"
    ",,,,,,,,,\n"
).encode("utf-8-sig")


def test_map_columns_pdr_format():
    m = map_columns(["Quyển", "Mã mục", "Tài liệu", "Hạn", "Xong?", "Link",
                     "Người phụ trách", "Việc cần làm"])
    assert m["part"] == ["Quyển"] and m["code"] == ["Mã mục"]
    assert m["title"] == ["Tài liệu"] and m["done"] == ["Xong?"]
    assert m["owner"] == ["Người phụ trách"] and m["due_on"] == ["Hạn"]


def test_parse_date():
    assert parse_date("18/12/2026") == "2026-12-18"
    assert parse_date("2026-12-18") == "2026-12-18"
    assert parse_date("") is None and parse_date("không rõ") is None


def test_to_doc_items_and_reimport_updates(tmp_path):
    items = to_doc_items(read_table(PDR_CSV, "theo-doi.csv"))
    assert len(items) == 2  # dòng trống bị bỏ
    a1, a2 = items
    assert a1["done"] == 1 and a1["status"] == "Đã nhận"
    assert a1["due_on"] == "2026-12-11" and a1["link"].startswith("https://")
    assert a2["done"] == 0 and a2["todo"] == "Cần bản kiểm toán"
    db = Database(tmp_path / "t.db")
    did = db.insert("deals", code="X", name="X")
    assert import_items(db, did, items) == (2, 0)
    items[1]["done"] = 1
    assert import_items(db, did, items) == (0, 2)
    assert db.df("SELECT SUM(done) AS n FROM doc_items")["n"].iloc[0] == 2


def test_missing_title_column_is_clear_error():
    import pytest
    with pytest.raises(ValueError, match="Tài liệu"):
        to_doc_items(read_table(b"A,B\n1,2\n", "x.csv"))
