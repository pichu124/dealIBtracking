# Bảng theo dõi thương vụ IB

App cá nhân theo dõi deal IB: pipeline theo bước, hồ sơ từng deal (tài liệu, câu hỏi,
nhà đầu tư/NDA, mốc, việc, phí), danh sách hạn sắp tới và bộ lọc mid-cap đọc từ kho
dữ liệu của vnstock-dashboard. Chạy trên máy anh, dữ liệu nằm trong một file SQLite.

Repo này **không ghi gì vào vnstock-dashboard**. Bộ lọc chỉ mở file Parquet trong
`data_warehouse` để đọc, không import code của repo đó (vì các module đó tạo thư mục
khi được import). App từ chối chạy nếu file DB bị đặt bên trong thư mục vnstock-dashboard.

## Cài đặt lần đầu (Windows, PowerShell)

```powershell
cd "$HOME\Projects"
gh repo clone pichu124/dealIBtracking
cd dealIBtracking
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Trong `.env`, sửa hai dòng:

- `IB_DB_PATH`: nơi đặt file dữ liệu deal, ví dụ `C:\Users\Administrator\Dropbox\IB-data\ib_deals.db`.
  Để trong Dropbox nhưng ngoài thư mục repo, để desktop và laptop dùng chung. Chỉ mở app
  trên một máy tại một thời điểm.

Repo nên để ngoài Dropbox (ví dụ `Projects`), hai máy đồng bộ code qua GitHub.
- `VNSTOCK_DASHBOARD_DIR`: thư mục repo vnstock-dashboard (có `data_warehouse` bên trong),
  hoặc thẳng thư mục kho dữ liệu (có `_meta` và `prices`), ví dụ `E:\Dropbox\vnstock_data`.
  Để trống nếu máy này không có dữ liệu; khi đó chỉ trang Bộ lọc mid-cap không dùng được.

## Chạy

Bấm đúp `chay.bat`, hoặc:

```powershell
.\.venv\Scripts\Activate.ps1
streamlit run app.py --server.port 8502
```

Mở http://localhost:8502. Lần đầu bấm **Tạo deal mẫu để xem thử** ở thanh bên (deal
hư cấu MAU-001), xem xong có thể xoá trong trang Hồ sơ deal hoặc để đó.

## Các trang

1. **Pipeline**: số deal theo bước, bảng deal đang mở, thêm deal mới. Bấm một dòng để mở hồ sơ.
2. **Hồ sơ deal**: thông tin chung và 6 tab. Các bảng sửa trực tiếp như Excel; thêm dòng ở
   cuối bảng, chọn dòng rồi bấm thùng rác để xoá, xong bấm **Lưu thay đổi**.
   - Tài liệu: danh mục hồ sơ, ưu tiên A/B, trạng thái, hạn, link Drive.
   - Câu hỏi: câu hỏi gửi khách và câu trả lời.
   - Nhà đầu tư: trạng thái từng NĐT (liên hệ → NDA → IM → gặp → term sheet), việc tiếp theo.
   - Mốc & việc, Phí.
   - Nhập checklist: chọn file CSV/Excel xuất từ Google Sheet "Theo dõi hồ sơ" (nhận đúng
     các cột Quyển, Mã mục, Tài liệu, …, Hạn, Xong?, Link). Nhập lại cùng file sẽ cập nhật
     theo Mã mục, không tạo trùng.
3. **Nhà đầu tư**: bảng NĐT × deal và danh bạ NĐT.
4. **Hạn sắp tới**: mọi mốc, việc, tài liệu, câu hỏi, việc với NĐT đến hạn trong N ngày,
   kể cả việc đã quá hạn. Tick rồi bấm **Đánh dấu xong**.
5. **Bộ lọc mid-cap**: lọc theo vốn hoá, ROE, nợ/vốn chủ, GTGD bình quân 20 phiên, sàn,
   ngành, tỷ lệ tự do chuyển nhượng. Tick mã rồi bấm **Tạo lead** để đưa vào pipeline ở bước
   Tiếp cận. **Lưu kết quả lọc** ghi file Parquet vào thư mục `screener` cạnh file DB.

## Dữ liệu bộ lọc đọc từ đâu

| File trong `data_warehouse` | Dùng cho |
|---|---|
| `_meta/fundamentals.parquet` | P/E, P/B, ROE, nợ/vốn chủ |
| `_meta/industry_classification.parquet` | tên công ty, ngành |
| `_meta/freefloat.parquet` | % tự do chuyển nhượng |
| `companies/ticker=X/overview.parquet` | số CP lưu hành, sàn |
| `prices/ticker=X/year=Y/*.parquet` | giá đóng cửa, GTGD 20 phiên |

Vốn hoá = số CP lưu hành × giá đóng cửa mới nhất (giá được đưa về nghìn đồng vì kho trộn
hai đơn vị). Dữ liệu chỉ mới bằng lần chạy pipeline gần nhất của vnstock-dashboard.

Chưa có: tăng trưởng doanh thu 3 năm và room ngoại (kho chưa lưu sẵn, để bản sau).
Công ty chưa niêm yết thì thêm tay ở trang Pipeline.

## Bảo mật dữ liệu khách hàng

- Dữ liệu deal chỉ nằm trong file DB ở `IB_DB_PATH`. `.gitignore` chặn `*.db` và `.env`,
  nên không có gì về khách hàng lên GitHub.
- Tài liệu không lưu trong app, chỉ lưu link Drive.
- **Sao lưu ngay** ở thanh bên chép file DB vào thư mục `backups` cạnh nó (giữ 30 bản).

## Kiểm thử

```powershell
python -m pytest -q
```

Có test riêng xác nhận bộ lọc không đổi bất kỳ file nào trong kho vnstock-dashboard.
