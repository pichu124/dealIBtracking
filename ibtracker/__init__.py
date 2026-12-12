"""Bảng theo dõi thương vụ IB."""

STAGES = [
    "Tiếp cận",
    "Đề xuất",
    "Ký HĐ tư vấn",
    "Chuẩn bị hồ sơ/IM",
    "Tiếp cận NĐT",
    "Thẩm định",
    "Đóng",
    "Huỷ",
]
OPEN_STAGES = STAGES[:-2]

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
