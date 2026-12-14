"""Bộ lọc mid-cap đọc kho dữ liệu của vnstock-dashboard, CHỈ ĐỌC.

Không import code của vnstock-dashboard: các module đó tạo thư mục và ghi file khi
được import. Ở đây chỉ mở file Parquet để đọc:

    data_warehouse/_meta/fundamentals.parquet            P/E, P/B, ROE, D/E, biên LN…
    data_warehouse/_meta/industry_classification.parquet ngành, tên công ty
    data_warehouse/_meta/freefloat.parquet               % tự do chuyển nhượng
    data_warehouse/companies/ticker=X/overview.parquet   số CP lưu hành, sàn
    data_warehouse/prices/ticker=X/year=Y/*.parquet      giá, khối lượng

Kết quả lưu ở cache riêng của app (thư mục cạnh file DB), không ghi vào kho.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

LOOKBACK_BARS = 20


@dataclass
class Criteria:
    mcap_min_bn: float = 1_000.0      # vốn hoá tối thiểu, tỷ VND
    mcap_max_bn: float = 10_000.0     # vốn hoá tối đa, tỷ VND
    roe_min: float | None = 10.0      # %
    de_max: float | None = 2.0        # nợ / vốn chủ, lần
    liq_min_bn: float | None = 1.0    # GTGD bình quân 20 phiên, tỷ VND
    freefloat_max: float | None = None  # % tự do chuyển nhượng tối đa (sở hữu cô đặc)
    exchanges: tuple[str, ...] = ()   # rỗng = mọi sàn
    industries: tuple[str, ...] = ()  # rỗng = mọi ngành


class WarehouseMissing(RuntimeError):
    pass


def _read(path: Path, columns: list[str] | None = None) -> pd.DataFrame:
    """Đọc một file Parquet (không bao giờ ghi)."""
    if not path.exists():
        return pd.DataFrame(columns=columns or [])
    table = pq.read_table(str(path))
    df = table.to_pandas()
    if columns:
        for c in columns:
            if c not in df.columns:
                df[c] = None
        df = df[columns]
    return df


def normalize_closes(closes: pd.Series) -> pd.Series:
    """Đưa giá về NGHÌN VND. Kho trộn hai đơn vị (nghìn và đồng) trong cùng chuỗi:
    ô lệch ~1000 lần so với trung vị các ô ≤ 500 thì chia 1000; chuỗi toàn ô > 5000
    coi là đơn vị đồng."""
    s = closes.astype(float)
    small = s[s <= 500]
    if len(small):
        med = small.median()
        if med > 0:
            big = s / med > 100
            s = s.where(~big, s / 1000)
    elif len(s) and s.median() > 5000:
        s = s / 1000
    return s


def _to_naive_ts(col: pd.Series) -> pd.Series:
    """Kho lẫn kiểu ngày giữa các năm (date, Timestamp, có/không múi giờ): đưa về một kiểu."""
    # giữ giờ địa phương như trong file, bỏ phần múi giờ (nếu có)
    return pd.to_datetime(col.astype(str).str.slice(0, 19), errors="coerce", format="mixed")


def _price_stats(ticker_dir: Path) -> dict | None:
    years = sorted((p for p in ticker_dir.glob("year=*") if p.is_dir()),
                   key=lambda p: p.name)
    frames = []
    for ydir in reversed(years[-2:]):
        for f in ydir.glob("*.parquet"):
            fr = pq.read_table(str(f), columns=["time", "close", "volume"]).to_pandas()
            fr["time"] = _to_naive_ts(fr["time"])
            frames.append(fr)
    if not frames:
        return None
    df = pd.concat(frames, ignore_index=True).dropna(subset=["close", "time"])
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df = df[df["close"] > 0].sort_values("time").tail(LOOKBACK_BARS)
    if df.empty:
        return None
    close_k = normalize_closes(df["close"])
    value_bn = close_k * 1000 * df["volume"].astype(float) / 1e9
    return {
        "close_k": float(close_k.iloc[-1]),
        "liq_bn": float(value_bn.mean()),
        "last_date": str(pd.to_datetime(df["time"].iloc[-1]).date()),
    }


def load_universe(warehouse: Path) -> pd.DataFrame:
    """Gộp các nguồn trong kho thành một bảng mỗi mã một dòng."""
    if warehouse is None or not (warehouse / "prices").exists():
        raise WarehouseMissing(
            f"Không thấy kho dữ liệu ở {warehouse}. Kiểm tra VNSTOCK_DASHBOARD_DIR trong .env."
        )
    meta = warehouse / "_meta"
    fund = _read(meta / "fundamentals.parquet",
                 ["ticker", "pe", "pb", "roe", "roa", "net_margin", "debt_to_equity",
                  "operating_cf", "updated_at"])
    ind = _read(meta / "industry_classification.parquet",
                ["ticker", "company_name", "primary_industry"])
    ff = _read(meta / "freefloat.parquet", ["ticker", "freefloat_pct"])

    rows = []
    companies = warehouse / "companies"
    for tdir in sorted((warehouse / "prices").glob("ticker=*")):
        tk = tdir.name.split("=", 1)[1]
        if len(tk) != 3 or not tk.isalpha():  # bỏ chỉ số, chứng quyền, ETF mã dài
            continue
        try:
            stats = _price_stats(tdir)
        except Exception:  # một mã lỗi dữ liệu không làm hỏng cả bộ lọc
            stats = None
        if stats is None:
            continue
        shares = exchange = name = None
        ov = companies / f"ticker={tk}" / "overview.parquet"
        if ov.exists():
            o = _read(ov, ["issue_share", "exchange", "company_name"])
            if len(o):
                shares = o["issue_share"].iloc[0]
                exchange = o["exchange"].iloc[0]
                name = o["company_name"].iloc[0]
        rows.append({"ticker": tk, "shares": shares, "exchange": exchange,
                     "overview_name": name, **stats})
    uni = pd.DataFrame(rows)
    if uni.empty:
        return uni
    uni = uni.merge(fund, on="ticker", how="left")
    uni = uni.merge(ind, on="ticker", how="left").merge(ff, on="ticker", how="left")
    uni["company_name"] = uni["company_name"].fillna(uni["overview_name"])
    uni = uni.drop(columns=["overview_name"])
    shares = pd.to_numeric(uni["shares"], errors="coerce")
    uni["mcap_bn"] = shares * uni["close_k"] * 1000 / 1e9
    return uni


def apply_criteria(uni: pd.DataFrame, c: Criteria) -> pd.DataFrame:
    if uni.empty:
        return uni
    m = uni["mcap_bn"].between(c.mcap_min_bn, c.mcap_max_bn)
    if c.roe_min is not None:
        m &= uni["roe"] >= c.roe_min
    if c.de_max is not None:
        m &= uni["debt_to_equity"].isna() | (uni["debt_to_equity"] <= c.de_max)
    if c.liq_min_bn is not None:
        m &= uni["liq_bn"] >= c.liq_min_bn
    if c.freefloat_max is not None:
        m &= uni["freefloat_pct"] <= c.freefloat_max
    if c.exchanges:
        m &= uni["exchange"].isin(c.exchanges)
    if c.industries:
        m &= uni["primary_industry"].isin(c.industries)
    out = uni[m.fillna(False)].copy()
    return rank(out)


def rank(df: pd.DataFrame) -> pd.DataFrame:
    """Điểm đơn giản 0–100: ROE cao, D/E thấp, thanh khoản cao, mỗi tiêu chí 1/3."""
    if df.empty:
        df["score"] = pd.Series(dtype=float)
        return df
    def pct_rank(s: pd.Series, ascending: bool = True) -> pd.Series:
        r = s.rank(pct=True, ascending=ascending)
        return r.fillna(0.5)
    score = (pct_rank(df["roe"]) + pct_rank(df["debt_to_equity"], ascending=False)
             + pct_rank(np.log1p(df["liq_bn"].clip(lower=0)))) / 3 * 100
    df["score"] = score.round(0)
    return df.sort_values(["score", "mcap_bn"], ascending=[False, False])


def save_results(df: pd.DataFrame, cache_dir: Path) -> Path:
    """Lưu kết quả lọc vào cache riêng của app."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"screener-{datetime.now():%Y%m%d-%H%M}.parquet"
    df.to_parquet(path, index=False)
    return path
