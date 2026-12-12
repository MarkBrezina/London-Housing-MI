"""Download and parse the three public sources.

  * UK House Price Index full file   - HM Land Registry / ONS (monthly)
  * Price Paid Data yearly files     - HM Land Registry (monthly updates)
  * Bank Rate, quoted mortgage rates, mortgage approvals - Bank of England IADB

Each fetch_* function writes raw files to data/raw/live/ and raises on failure.
Each load_* function parses a raw file into a tidy DataFrame and works on both
live files and the synthetic seed files (same layout).
"""
from __future__ import annotations

import datetime as dt
import io
from pathlib import Path

import pandas as pd
import requests

from boroughs import BOROUGHS, LONDON_REGION_CODE, PPD_TO_NAME

UA = {"User-Agent": "Mozilla/5.0 (London-Housing-MI data pipeline; github.com/MarkBrezina)"}
HPI_URL = ("https://publicdata.landregistry.gov.uk/market-trend-data/"
           "house-price-index-data/UK-HPI-full-file-{y}-{m:02d}.csv")
PPD_URL = "http://prod.publicdata.landregistry.gov.uk.s3-website-eu-west-1.amazonaws.com/pp-{y}.csv"
BOE_URL = ("https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp"
           "?csv.x=yes&Datefrom=01/Jan/1995&Dateto=now&SeriesCodes={code}"
           "&CSVF=TN&UsingCodes=Y&VPD=Y&VFD=N")

BOE_SERIES = {
    "IUMABEDR": "Bank Rate (monthly average)",
    "IUMBV34": "Quoted rate: 2-year fixed, 75% LTV",
    "IUMB482": "Quoted rate: 2-year fixed, 90% LTV",
    "IUMBV42": "Quoted rate: 5-year fixed, 75% LTV",
    "IUMTLMV": "Quoted rate: standard variable rate",
    "LPMVTVX": "Mortgage approvals for house purchase (number)",
}

PPD_COLS = ["tid", "price", "date", "postcode", "ptype", "new", "tenure", "paon", "saon",
            "street", "locality", "town", "district", "county", "category", "status"]

LONDON_CODES = {c for c, _, _ in BOROUGHS} | {LONDON_REGION_CODE}


# ----------------------------------------------------------------- fetchers
def fetch_hpi(out: Path, today: dt.date | None = None) -> str:
    """Try the most recent monthly full files until one exists. Returns URL used."""
    today = today or dt.date.today()
    y, m = today.year, today.month
    for _ in range(9):
        url = HPI_URL.format(y=y, m=m)
        r = requests.get(url, headers=UA, timeout=120)
        if r.status_code == 200 and r.content[:4] == b"Date":
            (out / "UK-HPI-full-file.csv").write_bytes(r.content)
            return url
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    raise RuntimeError("no UK HPI full file found in the last 9 months")


def fetch_ppd(out: Path, years: list[int]) -> list[str]:
    """Stream each yearly file and keep only Greater London rows (files are ~150 MB)."""
    urls = []
    for y in years:
        url = PPD_URL.format(y=y)
        kept = []
        with requests.get(url, headers=UA, stream=True, timeout=600) as r:
            r.raise_for_status()
            for line in r.iter_lines(decode_unicode=True):
                if line and '"GREATER LONDON"' in line:
                    kept.append(line)
        if len(kept) < 1000:
            raise RuntimeError(f"pp-{y}.csv: only {len(kept)} London rows")
        (out / f"pp-{y}.csv").write_text("\n".join(kept) + "\n")
        urls.append(url)
    return urls


def fetch_boe(out: Path, code: str) -> str:
    url = BOE_URL.format(code=code)
    r = requests.get(url, headers=UA, timeout=120)
    r.raise_for_status()
    text = r.text.lstrip("﻿")
    if not text.upper().startswith("DATE"):
        raise RuntimeError(f"{code}: unexpected response (not CSV)")
    (out / f"boe_{code}.csv").write_text(text)
    return url


# ------------------------------------------------------------------ loaders
def load_hpi(path: Path) -> pd.DataFrame:
    use = ["Date", "RegionName", "AreaCode", "AveragePrice", "Index", "SalesVolume",
           "DetachedPrice", "SemiDetachedPrice", "TerracedPrice", "FlatPrice", "12m%Change"]
    df = pd.read_csv(path, usecols=lambda c: c in use, low_memory=False)
    df = df[df["AreaCode"].isin(LONDON_CODES)].copy()
    df["date"] = pd.to_datetime(df["Date"], dayfirst=True, errors="coerce")
    df = df.dropna(subset=["date", "AveragePrice"]).drop(columns="Date")
    for c in df.columns:
        if c not in ("RegionName", "AreaCode", "date"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.sort_values(["AreaCode", "date"]).reset_index(drop=True)


def load_ppd(paths: list[Path]) -> pd.DataFrame:
    frames = [pd.read_csv(p, header=None, names=PPD_COLS, dtype=str, keep_default_na=False)
              for p in paths]
    df = pd.concat(frames, ignore_index=True)
    df = df[df["county"] == "GREATER LONDON"].copy()
    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    df["date"] = pd.to_datetime(df["date"].str[:10], errors="coerce")
    df["borough"] = df["district"].map(PPD_TO_NAME)
    return df


def load_boe(paths: dict[str, Path]) -> pd.DataFrame:
    out = []
    for code, p in paths.items():
        s = pd.read_csv(p)
        s.columns = [c.strip().upper() for c in s.columns]
        s["date"] = pd.to_datetime(s["DATE"], format="%d %b %Y", errors="coerce")
        s = s.dropna(subset=["date"]).set_index("date")[code.upper()]
        s = pd.to_numeric(s, errors="coerce")
        s.index = s.index.to_period("M").to_timestamp()
        out.append(s.groupby(level=0).last().rename(code))
    return pd.concat(out, axis=1).sort_index()


def read_text_csv(text: str) -> pd.DataFrame:  # small helper used by tests
    return pd.read_csv(io.StringIO(text))
