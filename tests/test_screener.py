import hashlib
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from ibtracker.screener import (Criteria, WarehouseMissing, apply_criteria,
                                load_universe, normalize_closes, save_results)


def _write_prices(root: Path, tk: str, close: float, volume: int, n: int = 25,
                  vnd_last: bool = False):
    d0 = date(2026, 11, 1)
    rows = [{"time": d0 + timedelta(days=i), "close": close, "volume": volume,
             "open": close, "high": close, "low": close, "ticker": tk} for i in range(n)]
    if vnd_last:
        rows[-1]["close"] = close * 1000  # ô đơn vị đồng lẫn trong chuỗi nghìn
    p = root / "prices" / f"ticker={tk}" / "year=2026"
    p.mkdir(parents=True)
    pd.DataFrame(rows).to_parquet(p / "part-0.parquet", index=False)


@pytest.fixture
def warehouse(tmp_path):
    wh = tmp_path / "Claude vnstock" / "data_warehouse"
    # AAA: 100 triệu CP × 50 nghìn = 5.000 tỷ, ROE 18, D/E 0.8, GTGD 5 tỷ
    _write_prices(wh, "AAA", 50.0, 100_000, vnd_last=True)
    # BBB: 500 triệu CP × 60 nghìn = 30.000 tỷ (quá lớn)
    _write_prices(wh, "BBB", 60.0, 1_000_000)
    # CCC: 50 triệu CP × 40 nghìn = 2.000 tỷ, ROE 6 (thấp)
    _write_prices(wh, "CCC", 40.0, 200_000)
    # DDD: 80 triệu CP × 30 nghìn = 2.400 tỷ, ROE 15, D/E 3.5 (nợ cao)
    _write_prices(wh, "DDD", 30.0, 300_000)
    _write_prices(wh, "VNINDEX", 1200.0, 1)  # chỉ số, bị bỏ qua
    shares = {"AAA": 100e6, "BBB": 500e6, "CCC": 50e6, "DDD": 80e6}
    for tk, sh in shares.items():
        c = wh / "companies" / f"ticker={tk}"
        c.mkdir(parents=True)
        pd.DataFrame([{"ticker": tk, "issue_share": sh, "exchange": "HOSE",
                       "company_name": f"Công ty {tk}"}]).to_parquet(c / "overview.parquet")
    meta = wh / "_meta"
    meta.mkdir()
    pd.DataFrame([
        {"ticker": "AAA", "pe": 10, "pb": 1.5, "roe": 18, "debt_to_equity": 0.8},
        {"ticker": "BBB", "pe": 12, "pb": 2.0, "roe": 20, "debt_to_equity": 0.5},
        {"ticker": "CCC", "pe": 20, "pb": 1.0, "roe": 6, "debt_to_equity": 0.3},
        {"ticker": "DDD", "pe": 8, "pb": 1.2, "roe": 15, "debt_to_equity": 3.5},
    ]).to_parquet(meta / "fundamentals.parquet")
    pd.DataFrame([{"ticker": t, "company_name": f"CTCP {t}", "primary_industry": "Bán lẻ"}
                  for t in shares]).to_parquet(meta / "industry_classification.parquet")
    pd.DataFrame([{"ticker": "AAA", "freefloat_pct": 30.0}]).to_parquet(
        meta / "freefloat.parquet")
    return wh


def _fingerprint(root: Path) -> dict:
    return {str(p): (p.stat().st_mtime_ns, hashlib.md5(p.read_bytes()).hexdigest())
            for p in sorted(root.rglob("*")) if p.is_file()}


def test_normalize_closes_mixed_units():
    s = normalize_closes(pd.Series([50.0, 51.0, 52000.0]))
    assert s.tolist() == [50.0, 51.0, 52.0]
    assert normalize_closes(pd.Series([660.0, 650.0])).tolist() == [660.0, 650.0]
    assert normalize_closes(pd.Series([77700.0, 78000.0])).tolist() == [77.7, 78.0]


def test_universe_and_filter(warehouse):
    uni = load_universe(warehouse)
    assert set(uni["ticker"]) == {"AAA", "BBB", "CCC", "DDD"}
    aaa = uni.set_index("ticker").loc["AAA"]
    assert aaa["mcap_bn"] == pytest.approx(5000)
    assert aaa["liq_bn"] == pytest.approx(5.0)
    assert aaa["company_name"] == "CTCP AAA"
    res = apply_criteria(uni, Criteria())
    assert res["ticker"].tolist() == ["AAA"]
    loose = apply_criteria(uni, Criteria(roe_min=None, de_max=None))
    assert set(loose["ticker"]) == {"AAA", "CCC", "DDD"}
    assert loose["score"].between(0, 100).all()
    assert apply_criteria(uni, Criteria(freefloat_max=20)).empty


def test_screener_never_writes_to_warehouse(warehouse, tmp_path):
    before = _fingerprint(warehouse.parent)
    res = apply_criteria(load_universe(warehouse), Criteria())
    out = save_results(res, tmp_path / "app-data" / "screener")
    assert out.exists() and not str(out).startswith(str(warehouse.parent))
    assert _fingerprint(warehouse.parent) == before


def test_missing_warehouse(tmp_path):
    with pytest.raises(WarehouseMissing):
        load_universe(tmp_path / "nowhere")


def test_warehouse_dir_accepts_repo_or_warehouse(tmp_path):
    from ibtracker.config import Settings

    repo = tmp_path / "repo"
    (repo / "data_warehouse" / "_meta").mkdir(parents=True)
    assert Settings(tmp_path / "x.db", repo).warehouse_dir == repo / "data_warehouse"

    wh = tmp_path / "vnstock_data"
    (wh / "_meta").mkdir(parents=True)
    assert Settings(tmp_path / "x.db", wh).warehouse_dir == wh


def test_price_stats_mixed_time_types(tmp_path):
    import datetime as dt

    import pyarrow as pa
    import pyarrow.parquet as pq

    from ibtracker.screener import _price_stats

    tdir = tmp_path / "ticker=ABC"
    y1 = tdir / "year=2025"
    y2 = tdir / "year=2026"
    y1.mkdir(parents=True)
    y2.mkdir(parents=True)
    pq.write_table(pa.table({"time": [dt.date(2025, 12, 30), dt.date(2025, 12, 31)],
                             "close": [10.0, 11.0], "volume": [100, 100]}),
                   y1 / "part-0.parquet")
    pq.write_table(pa.table({"time": pd.to_datetime(["2026-01-02", "2026-01-05"]),
                             "close": [12.0, 13.0], "volume": [100, 100]}),
                   y2 / "part-0.parquet")
    st = _price_stats(tdir)
    assert st["close_k"] == 13.0
    assert st["last_date"] == "2026-01-05"
