import io

import pandas as pd
import pytest

from ibtracker.db import Database
from ibtracker.pipeline_import import import_deals, map_stage, read_pipeline, to_deals

HEADER = ["Product Type  (Loại nghiệp vụ)", "Sub-Product  (Chi tiết)", "Deal ID",
          "Project Codename  (Tên mã bảo mật)", "Client Name  (BẢO MẬT)", "Sector  (Ngành)",
          "Deal Stage  (Trạng thái)", "Probability  ", "Role  (Vai trò)",
          "Deal Size  (tỷ VND)", "Gross Fee   %", "Fee Share %  (Tỷ lệ hưởng)",
          "Estimated Fee  (tỷ VND)", "Weighted Fee  (tỷ VND)", "MD in Charge  (Lãnh đạo PT)",
          "Deal Team", "Mandate Signed  (Ngày ký HĐ)", "Expected Closing  (Ngày chốt DK)",
          "Revenue Quarter  (Quý ghi nhận)", "Fees Received  (Phí đã thu, tỷ)",
          "Key Risks / Blockers", "Conflict Check", "Source of Deal", "Last Updated",
          "Notes", "Next Milestone / Action"]


def _xlsx(rows):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        pd.DataFrame([["x"]]).to_excel(w, sheet_name="Dashboard", index=False, header=False)
        pd.DataFrame([HEADER, *rows]).to_excel(w, sheet_name="Master Pipeline",
                                              index=False, header=False)
    return buf.getvalue()


ROWS = [
    ["ECM", "IPO", "CM-2026-001", None, "CTCP Ví Dụ Một", "Bất động sản", "5. Execution",
     0.8, "Issuance Advisor", 1000, 0.001, 1, 1.0, 0.8, "MD A", "1 VP", 45971, 46101,
     "Q1-2026", 0, "Chờ pháp lý", "Cleared", "Referral", 46249, None, "Nộp hồ sơ"],
    ["DCM", "Trái phiếu", None, None, "CTCP Ví Dụ Hai", "Nhựa", "8. On Hold", 0.25, None,
     200, 0.02, 0.6, 4, 0, "MD B", None, None, None, None, None, None, None, None, None,
     "Chờ thị trường", None],
    ["ECM", "Riêng lẻ", None, None, "CTCP Ví Dụ Ba", "Giấy", "9. Dead / Lost", 0, None, 20,
     0.03, None, 0, 0, None, None, None, None, None, None, None, None, None, None,
     "Không khả thi", None],
    [None] * len(HEADER),
]


def test_map_stage():
    assert map_stage("1. Origination") == "Tiếp cận"
    assert map_stage("8. On Hold") == "Tạm dừng"
    assert map_stage("9. Dead / Lost") == "Huỷ"
    assert map_stage("Closed - Won") == "Đóng"


def test_read_and_import(tmp_path):
    items = to_deals(read_pipeline(_xlsx(ROWS), "pipeline.xlsx"))
    assert [i["client"] for i in items] == ["CTCP Ví Dụ Một", "CTCP Ví Dụ Hai", "CTCP Ví Dụ Ba"]
    first = items[0]
    assert first["stage"] == "Tiếp cận NĐT"
    assert first["expected_closing"] == "2026-03-20"
    assert first["fee"]["pct"] == pytest.approx(0.1)
    assert items[2]["closed_reason"] == "Không khả thi"

    db = Database(tmp_path / "t.db")
    assert import_deals(db, items) == (3, 0)
    deals = db.deals()
    assert set(deals["stage"]) == {"Tiếp cận NĐT", "Tạm dừng", "Huỷ"}
    assert "CM-2026-001" in set(deals["code"])

    # nhập lại: cập nhật, không tạo trùng
    assert import_deals(db, items) == (0, 3)
    assert len(db.deals()) == 3
    assert len(db.df("SELECT * FROM fee_terms")) == 3
    assert len(db.df("SELECT * FROM milestones")) == 2


def test_no_pipeline_sheet():
    buf = io.BytesIO()
    pd.DataFrame({"a": [1]}).to_excel(buf, index=False)
    with pytest.raises(ValueError):
        read_pipeline(buf.getvalue(), "x.xlsx")
