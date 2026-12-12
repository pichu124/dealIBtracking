"""Một deal MẪU hư cấu để xem thử giao diện. Không chứa dữ liệu khách hàng thật.

Chạy: python -m ibtracker.seed
"""
from __future__ import annotations

from datetime import date, timedelta

from .config import load_settings
from .db import Database


def seed(db: Database, today: date | None = None) -> int:
    today = today or date.today()
    d = lambda n: (today + timedelta(days=n)).isoformat()  # noqa: E731
    if db.one("SELECT id FROM deals WHERE code = 'MAU-001'"):
        return int(db.one("SELECT id FROM deals WHERE code = 'MAU-001'")["id"])
    cid = db.insert("clients", name="Công ty CP Mẫu Phân Phối (ví dụ)",
                    industry="Phân phối ô tô", contact_name="Chị A (ví dụ)")
    did = db.insert("deals", code="MAU-001", name="Gọi vốn cổ phần – deal mẫu",
                    client_id=cid, deal_type="Gọi vốn cổ phần riêng lẻ",
                    stage="Chuẩn bị hồ sơ/IM", priority="A", value_estimate_bn=300,
                    next_step="Gửi đề xuất dịch vụ và khung hợp tác")
    db.insert("fee_terms", deal_id=did, kind="Phí cố định", basis="Theo giai đoạn",
              status="Đề xuất", notes="Chưa chốt")
    db.insert("fee_terms", deal_id=did, kind="Phí thành công", pct=2.0,
              basis="% giá trị vốn huy động", status="Đề xuất")
    db.insert("milestones", deal_id=did, title="Họp khởi động với khách", due_on=d(-8),
              done_on=d(-8))
    db.insert("milestones", deal_id=did, title="Nhận tài liệu ưu tiên A", due_on=d(-1))
    db.insert("milestones", deal_id=did, title="Nhận phần còn lại + trả lời câu hỏi",
              due_on=d(6))
    db.insert("tasks", deal_id=did, title="Gửi đề xuất dịch vụ", owner="Anh", due_on=d(3))
    for i, (title, prio, done) in enumerate([
        ("Giấy chứng nhận ĐKDN", "A", 1), ("BCTC 3 năm gần nhất", "A", 1),
        ("Điều lệ công ty", "A", 0), ("Danh sách cổ đông", "A", 0),
        ("Kế hoạch kinh doanh 3–5 năm", "B", 0), ("Hợp đồng đại lý với hãng", "B", 0),
    ], start=1):
        db.insert("doc_items", deal_id=did, part="A" if prio == "A" else "B",
                  code=f"A{i}", title=title, priority=prio, done=done,
                  status="Đã nhận" if done else "Chưa có",
                  due_on=d(-1) if prio == "A" else d(6))
    db.insert("questions", deal_id=did, code="B1",
              question="Cơ cấu doanh thu theo mảng 3 năm gần nhất?", due_on=d(6))
    for name, kind, status in [("Quỹ mẫu Alpha", "Quỹ PE", "Đã ký NDA"),
                               ("Nhà đầu tư chiến lược Beta", "Chiến lược", "Đã liên hệ")]:
        iid = db.find_or_create_investor(name, kind)
        db.insert("deal_investors", deal_id=did, investor_id=iid, status=status,
                  next_action="Gửi teaser", next_action_on=d(5))
    return did


if __name__ == "__main__":
    s = load_settings()
    deal_id = seed(Database(s.db_path))
    print(f"Đã tạo deal mẫu MAU-001 (id {deal_id}) trong {s.db_path}")
