"""Bảng theo dõi thương vụ IB."""

STAGES = [
    "Tiếp cận",
    "Đề xuất",
    "Ký HĐ tư vấn",
    "Chuẩn bị hồ sơ/IM",
    "Tiếp cận NĐT",
    "Thẩm định",
    "Tạm dừng",
    "Đóng",
    "Huỷ",
]
# Deal đang chạy: không tính Tạm dừng, Đóng, Huỷ
OPEN_STAGES = STAGES[:-3]

INVESTOR_STATUSES = [
    "Đã liên hệ",
    "Đã ký NDA",
    "Đã nhận IM",
    "Đã gặp",
    "Term sheet",
    "Dừng",
]

DOC_STATUSES = ["Chưa có", "Đã nhận một phần", "Đã nhận", "Không áp dụng"]
FEE_KINDS = ["Phí cố định", "Phí thành công", "Phí khác"]
FEE_STATUSES = ["Đề xuất", "Đang đàm phán", "Đã chốt"]
