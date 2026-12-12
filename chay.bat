@echo off
rem Mở Bảng theo dõi thương vụ IB (http://localhost:8502)
cd /d "%~dp0"
call .venv\Scripts\activate.bat
streamlit run app.py --server.port 8502
