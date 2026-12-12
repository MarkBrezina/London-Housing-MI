"""End-to-end build: fetch -> validate -> transform (SQL) -> model -> publish JSON.

    python pipeline/build.py            # try live sources, fall back to seed per source
    python pipeline/build.py --offline  # seed data only (no network)

Writes site/data/*.json, which the static dashboards read.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
import traceback
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import analytics  # noqa: E402
import model  # noqa: E402
import seed  # noqa: E402
import sources  # noqa: E402
from boroughs import BOROUGHS, LONDON_REGION_CODE  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "site" / "data"
SQL = ROOT / "sql"


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _clean(o):
    if isinstance(o, float):
        return None if (np.isnan(o) or np.isinf(o)) else o
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def jdump(name, obj):
    obj = _clean(obj)

    def default(o):
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if np.isnan(o) else float(o)
        if isinstance(o, (pd.Timestamp, dt.date)):
            return o.isoformat()[:10]
        raise TypeError(type(o))
    (OUT / name).write_text(json.dumps(obj, default=default, separators=(",", ":"), allow_nan=False))


def get_sources(offline: bool, years: list[int]):
    live, seed_dir = RAW / "live", RAW / "seed"
    live.mkdir(parents=True, exist_ok=True)
    status = {}

    def ensure_seed():
        if not (seed_dir / "UK-HPI-full-file.csv").exists():
            seed.main(ROOT)

    # UK HPI
    try:
        if offline:
            raise RuntimeError("offline build")
        url = sources.fetch_hpi(live)
        hpi_path, status["hpi"] = live / "UK-HPI-full-file.csv", {"mode": "live", "url": url}
    except Exception as e:  # noqa: BLE001
        ensure_seed()
        hpi_path, status["hpi"] = seed_dir / "UK-HPI-full-file.csv", {"mode": "seed", "error": str(e)[:200]}
    log(f"UK HPI: {status['hpi']['mode']}")

    # Price Paid Data
    try:
        if offline:
            raise RuntimeError("offline build")
        urls = sources.fetch_ppd(live, years)
        ppd_paths, status["ppd"] = [live / f"pp-{y}.csv" for y in years], {"mode": "live", "url": urls}
    except Exception as e:  # noqa: BLE001
        ensure_seed()
        ppd_paths = sorted(seed_dir.glob("pp-*.csv"))
        status["ppd"] = {"mode": "seed", "error": str(e)[:200]}
    log(f"Price Paid: {status['ppd']['mode']}")

    # Bank of England, series by series
    boe_paths = {}
    for code in sources.BOE_SERIES:
        try:
            if offline:
                raise RuntimeError("offline build")
            url = sources.fetch_boe(live, code)
            boe_paths[code], status[f"boe_{code}"] = live / f"boe_{code}.csv", {"mode": "live", "url": url}
        except Exception as e:  # noqa: BLE001
            ensure_seed()
            boe_paths[code] = seed_dir / f"boe_{code}.csv"
            status[f"boe_{code}"] = {"mode": "seed", "error": str(e)[:200]}
    log("BoE: " + ", ".join(f"{c}={status['boe_' + c]['mode']}" for c in sources.BOE_SERIES))
    return hpi_path, ppd_paths, boe_paths, status


def quality_checks(hpi, ppd, sales, boe) -> list[dict]:
    q = []

    def add(source, check, ok, detail, warn=False):
        q.append({"source": source, "check": check,
                  "result": "pass" if ok else ("warn" if warn else "fail"), "detail": detail})

    codes = set(hpi["AreaCode"])
    missing = [n for c, n, _ in BOROUGHS if c not in codes]
    add("UK HPI", "All 33 boroughs and the London region present", not missing and LONDON_REGION_CODE in codes,
        "missing: " + ", ".join(missing) if missing else "33 boroughs + London")
    last = hpi["date"].max()
    gaps = hpi.groupby("AreaCode")["date"].apply(lambda s: s.diff().dt.days.gt(31).sum()).sum()
    add("UK HPI", "No gaps in monthly series", gaps == 0, f"{gaps} gaps")
    add("UK HPI", "Latest month is recent", (pd.Timestamp.today() - last).days < 150,
        f"latest month {last:%b %Y}; the two most recent months are provisional and revised", warn=True)
    add("Price Paid", "Rows loaded for Greater London", len(ppd) > 1000, f"{len(ppd):,} raw rows")
    dup = ppd["tid"].duplicated().sum()
    add("Price Paid", "Duplicate transaction IDs", True, f"{dup:,} duplicates collapsed")
    catb = (ppd["category"] == "B").sum()
    add("Price Paid", "Category B (repossessions, buy-to-let company sales) excluded", True,
        f"{catb:,} rows excluded")
    other = (ppd["ptype"] == "O").sum()
    add("Price Paid", "Property type 'Other' excluded", True, f"{other:,} rows excluded")
    unmapped = ppd["borough"].isna().sum()
    add("Price Paid", "Every row maps to a borough", unmapped == 0, f"{unmapped:,} rows without a borough",
        warn=True)
    kept = len(sales) / max(1, len(ppd))
    add("Price Paid", "Share of rows kept after cleaning", kept > 0.75, f"{kept:.1%} kept", warn=True)
    recent = sales["sale_date"].max()
    add("Price Paid", "Recent months are incomplete", True,
        f"latest sale {recent:%d %b %Y}; registrations lag by weeks to months, so recent volumes are understated")
    for code, label in sources.BOE_SERIES.items():
        s = boe[code].dropna() if code in boe else pd.Series(dtype=float)
        add("Bank of England", f"{code} - {label}", len(s) > 24,
            f"{len(s)} months, latest {s.index.max():%b %Y}" if len(s) else "no data")
    return q


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--years", type=int, default=4, help="number of Price Paid years to load")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    this_year = dt.date.today().year
    years = list(range(this_year - a.years + 1, this_year + 1))

    hpi_path, ppd_paths, boe_paths, status = get_sources(a.offline, years)
    hpi = sources.load_hpi(hpi_path)
    ppd = sources.load_ppd(ppd_paths)
    boe = sources.load_boe(boe_paths)
    log(f"loaded: HPI {len(hpi):,} rows, PPD {len(ppd):,} rows, BoE {boe.shape}")

    con = duckdb.connect()
    con.register("ppd_raw", ppd)
    for f in ["01_clean_sales.sql", "02_borough_month.sql"]:
        con.execute((SQL / f).read_text())
    sales = con.execute("SELECT * FROM sales").df()
    sales["sale_date"] = pd.to_datetime(sales["sale_date"])
    borough_month = con.execute("SELECT * FROM borough_month").df()
    log(f"clean sales: {len(sales):,}")

    hpi_b = hpi[hpi["AreaCode"] != LONDON_REGION_CODE]
    scored, metrics = model.run(sales, hpi_b)
    log(f"model: MdAPE {metrics['mdape']:.1%} vs baseline {metrics['baseline_mdape']:.1%}")

    con.register("scored", scored[["district", "borough", "price", "ptype", "residual", "sale_date"]])
    districts = con.execute((SQL / "03_district_summary.sql").read_text() + "SELECT * FROM district_summary").df()

    areas, series = analytics.borough_metrics(hpi_b, scored)
    lon = hpi[hpi["AreaCode"] == LONDON_REGION_CODE].set_index("date")
    risk = analytics.calibrate_risk(hpi, boe)
    quality = quality_checks(hpi, ppd, sales, boe)

    # Opportunity screen: last 12 months, sold >= 15% below the model value
    cut = scored["sale_date"].max() - pd.DateOffset(months=12)
    recent = scored[scored["sale_date"] > cut]
    implausible = recent["residual"] < np.log(0.40)   # >60% below: likely not an open-market sale
    quality.append({"source": "Pricing model", "check": "Sales >60% below model excluded from the screen",
                    "result": "pass", "detail": f"{int(implausible.sum()):,} of {len(recent):,} recent sales "
                    "(typically right-to-buy, shared ownership or transfers between relatives)"})
    opp = recent[~implausible & (recent["residual"] <= np.log(0.85))].nsmallest(600, "residual")
    opportunities = [{
        "date": r.sale_date.strftime("%Y-%m-%d"), "price": int(r.price), "indexed": int(round(r.indexed_price, -2)),
        "model": int(round(r.model_value, -2)), "discount": round(float(np.exp(r.residual) - 1), 4),
        "postcode": r.postcode, "street": r.street.title(), "district": r.district, "borough": r.borough,
        "type": r.ptype, "new": bool(r.is_new), "tenure": r.tenure,
    } for r in opp.itertuples()]

    bm = borough_month.copy()
    bm["month"] = pd.to_datetime(bm["month"]).dt.strftime("%Y-%m")

    live_all = all(v["mode"] == "live" for v in status.values())
    rates = boe[boe.index >= "2000-01-01"]
    jdump("meta.json", {
        "built_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M"),
        "data_mode": "live" if live_all else ("seed" if all(v["mode"] == "seed" for v in status.values()) else "mixed"),
        "sources": status, "hpi_latest": hpi["date"].max().strftime("%Y-%m"),
        "ppd_latest": sales["sale_date"].max().strftime("%Y-%m-%d"), "ppd_years": years,
        "attribution": [
            "Contains HM Land Registry data © Crown copyright and database right 2026. "
            "This data is licensed under the Open Government Licence v3.0.",
            "UK House Price Index: HM Land Registry, Office for National Statistics, Registers of Scotland "
            "and Land & Property Services Northern Ireland (OGL v3.0).",
            "Bank of England Database (IADB), used under the Bank of England's terms of use.",
            "Borough boundaries: radoi90/housequest-data (derived from ONS/OS open data).",
        ],
    })
    jdump("overview.json", {
        "london_price": round(float(lon["AveragePrice"].iloc[-1])),
        "london_chg_12m": round(float(lon["AveragePrice"].iloc[-1] / lon["AveragePrice"].iloc[-13] - 1), 4),
        "london_flat": round(float(lon["FlatPrice"].iloc[-1])) if lon["FlatPrice"].notna().any() else None,
        "hpi_month": lon.index[-1].strftime("%Y-%m"),
        "sales_12m": int((scored["sale_date"] > cut).sum()),
        "bank_rate": float(boe["IUMABEDR"].dropna().iloc[-1]),
        "fix2y75": float(boe["IUMBV34"].dropna().iloc[-1]),
        "fix2y90": float(boe["IUMB482"].dropna().iloc[-1]),
        "fix5y75": float(boe["IUMBV42"].dropna().iloc[-1]),
        "svr": float(boe["IUMTLMV"].dropna().iloc[-1]),
        "approvals": float(boe["LPMVTVX"].dropna().iloc[-1]),
        "rates_month": boe.dropna(how="all").index[-1].strftime("%Y-%m"),
        "london_series": {"dates": [d.strftime("%Y-%m") for d in lon.index[lon.index >= "2000-01-01"]],
                          "price": [round(float(v)) for v in lon["AveragePrice"][lon.index >= "2000-01-01"]]},
        "opportunities": len(opportunities), "mdape": metrics["mdape"],
    })
    jdump("boroughs.json", areas)
    jdump("hpi_series.json", series)
    jdump("borough_month.json", bm.to_dict(orient="records"))
    jdump("districts.json", districts.round(4).to_dict(orient="records"))
    jdump("opportunities.json", opportunities)
    jdump("model.json", metrics)
    jdump("rates.json", {"dates": [d.strftime("%Y-%m") for d in rates.index],
                         "labels": sources.BOE_SERIES,
                         **{c: [None if pd.isna(v) else round(float(v), 4) for v in rates[c]] for c in rates.columns}})
    jdump("risk_params.json", risk)
    jdump("quality.json", quality)
    log(f"done: {len(opportunities)} opportunities, data mode {'live' if live_all else 'not fully live'}")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
