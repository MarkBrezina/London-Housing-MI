"""Area-level analytics (trend, seasonality, momentum) and credit-risk calibration."""
from __future__ import annotations

import numpy as np
import pandas as pd

from boroughs import LONDON_REGION_CODE


def seasonal_factors(s: pd.Series, years: int = 15) -> list[float]:
    """Classical decomposition on log prices: 2x12 centred moving-average trend,
    then the average deviation by calendar month. Returns 12 factors in % (Jan..Dec)."""
    s = np.log(s.dropna()).iloc[-years * 12:]
    trend = s.rolling(12, center=True).mean().rolling(2).mean().shift(-1)
    dev = (s - trend).dropna()
    f = dev.groupby(dev.index.month).mean()
    f = f - f.mean()
    return [round(float(100 * (np.exp(f.get(m, 0)) - 1)), 3) for m in range(1, 13)]


def trend_gap(s: pd.Series, years: int = 20) -> tuple[float, list]:
    """Fit log-linear long-run trend over `years`; return gap of latest price to
    trend (negative = below long-run trend) and the trend line itself."""
    s = s.dropna().iloc[-years * 12:]
    t = np.arange(len(s))
    b, a = np.polyfit(t, np.log(s.values), 1)
    fit = np.exp(a + b * t)
    return float(s.values[-1] / fit[-1] - 1), [round(float(v)) for v in fit]


def borough_metrics(hpi: pd.DataFrame, scored: pd.DataFrame) -> tuple[list[dict], dict]:
    rows, series = [], {}
    last12 = scored[scored["sale_date"] > scored["sale_date"].max() - pd.DateOffset(months=12)]
    for name, g in hpi.groupby("RegionName"):
        s = g.set_index("date")["AveragePrice"]
        gap, fit = trend_gap(s)
        flat = g.set_index("date")["FlatPrice"]
        sales = last12[last12["borough"] == name]
        rows.append({
            "borough": name, "code": g["AreaCode"].iloc[0],
            "price": round(float(s.iloc[-1])), "flat_price": round(float(flat.iloc[-1])) if flat.notna().any() else None,
            "chg_3m": round(float(s.iloc[-1] / s.iloc[-4] - 1), 4),
            "chg_12m": round(float(s.iloc[-1] / s.iloc[-13] - 1), 4),
            "cagr_5y": round(float((s.iloc[-1] / s.iloc[-61]) ** (1 / 5) - 1), 4),
            "cagr_10y": round(float((s.iloc[-1] / s.iloc[-121]) ** (1 / 10) - 1), 4),
            "from_peak": round(float(s.iloc[-1] / s.iloc[-60:].max() - 1), 4),
            "trend_gap": round(gap, 4),
            "sales_12m": int(len(sales)),
            "median_residual": round(float(sales["residual"].median()), 4) if len(sales) else None,
            "share_10pct_below": round(float((sales["residual"] < np.log(0.9)).mean()), 4) if len(sales) else None,
            "seasonality": seasonal_factors(s),
        })
        keep = s.index >= "2000-01-01"
        series[name] = {
            "dates": [d.strftime("%Y-%m") for d in s.index[keep]],
            "price": [round(float(v)) for v in s[keep]],
            "flat": [None if pd.isna(v) else round(float(v)) for v in flat[keep]],
            "volume": [None if pd.isna(v) else int(v) for v in g.set_index("date")["SalesVolume"][keep]],
            "trend": fit,
            "trend_start": s.index[-len(fit)].strftime("%Y-%m"),
        }
    return rows, series


def calibrate_risk(hpi: pd.DataFrame, boe: pd.DataFrame, years: int = 10) -> dict:
    lon = hpi[hpi["AreaCode"] == LONDON_REGION_CODE].set_index("date")["AveragePrice"]
    r = np.log(lon).diff().dropna().iloc[-years * 12:]
    out = {"hpi_window_years": years,
           "london_mu": round(float(r.mean() * 12), 4),
           "london_sigma": round(float(r.std() * np.sqrt(12)), 4),
           "london_max_drawdown": round(float((lon / lon.cummax() - 1).min()), 4),
           "boroughs": {}}
    for name, g in hpi[hpi["AreaCode"] != LONDON_REGION_CODE].groupby("RegionName"):
        rb = np.log(g.set_index("date")["AveragePrice"]).diff().dropna().iloc[-years * 12:]
        rb, rl = rb.align(r, join="inner")
        beta = float(np.cov(rb, rl)[0, 1] / rl.var()) if len(rl) > 12 else 1.0
        resid = rb - beta * rl
        out["boroughs"][name] = {"beta": round(beta, 3), "idio_sigma": round(float(resid.std() * np.sqrt(12)), 4)}

    bank = boe["IUMABEDR"].dropna() / 100
    d = bank.diff().dropna()
    x = bank.shift(1).loc[d.index]
    slope, intercept = np.polyfit(x.values, d.values, 1)
    dt = 1 / 12
    a = max(0.02, -slope / dt)
    b = float(-intercept / slope) if slope < 0 else float(bank.mean())
    sigma = float((d - (intercept + slope * x)).std() / np.sqrt(dt))
    last = boe.ffill().iloc[-1]
    out["rates"] = {
        "vasicek_a": round(a, 4), "vasicek_b": round(min(max(b, 0.0), 0.08), 4),
        "vasicek_sigma": round(sigma, 4), "fit_from": bank.index[0].strftime("%Y-%m"),
        "bank_rate": round(float(last.get("IUMABEDR", np.nan)) / 100, 5),
        "spread_2y75": round(float(last.get("IUMBV34", np.nan) - last.get("IUMABEDR", np.nan)) / 100, 5),
        "spread_2y90": round(float(last.get("IUMB482", np.nan) - last.get("IUMABEDR", np.nan)) / 100, 5),
        "spread_svr": round(float(last.get("IUMTLMV", np.nan) - last.get("IUMABEDR", np.nan)) / 100, 5),
        "as_of": boe.dropna(how="all").index[-1].strftime("%Y-%m"),
    }
    return out
