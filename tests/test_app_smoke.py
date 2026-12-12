"""Chạy thử mọi trang của app bằng AppTest của Streamlit (không mở trình duyệt)."""
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
from ibtracker.db import Database  # noqa: E402
from ibtracker.seed import seed  # noqa: E402
from tests.test_screener import warehouse  # noqa: E402,F401

APP = str(Path(__file__).resolve().parent.parent / "app.py")
PAGES = ["Pipeline", "Hồ sơ deal", "Nhà đầu tư", "Hạn sắp tới", "Bộ lọc mid-cap"]


@pytest.fixture
def env(tmp_path, warehouse, monkeypatch):  # noqa: F811
    db_path = tmp_path / "app" / "ib.db"
    seed(Database(db_path))
    monkeypatch.setenv("IB_DB_PATH", str(db_path))
    monkeypatch.setenv("VNSTOCK_DASHBOARD_DIR", str(warehouse.parent))
    return db_path


@pytest.mark.parametrize("page", PAGES)
def test_page_renders(env, page):
    at = st_testing.AppTest.from_file(APP, default_timeout=30)
    at.session_state["page"] = page
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    if page == "Bộ lọc mid-cap":
        assert any("1 mã" in m.value for m in at.markdown)


def test_refuses_db_inside_vnstock(tmp_path, warehouse, monkeypatch):  # noqa: F811
    monkeypatch.setenv("IB_DB_PATH", str(warehouse.parent / "ib.db"))
    monkeypatch.setenv("VNSTOCK_DASHBOARD_DIR", str(warehouse.parent))
    at = st_testing.AppTest.from_file(APP, default_timeout=30)
    at.run()
    assert at.error and "không được ghi" in at.error[0].value
    assert not (warehouse.parent / "ib.db").exists()
