@echo off
rem Mở Bảng theo dõi thương vụ IB (http://localhost:8502)
rem Mỗi lần mở: lấy bản code mới nhất từ GitHub và cài thư viện còn thiếu.
cd /d "%~dp0"
git pull --ff-only --quiet
call .venv\Scripts\activate.bat
python -m pip install -q --disable-pip-version-check -r requirements.txt
streamlit run app.py --server.port 8502
