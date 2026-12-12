"""Synthetic seed data, written in the SAME file formats as the real sources.

Why this exists: the published dashboard must work before the first pipeline
run (and if a source is down), and the parsers should be testable offline.
Everything produced here is SYNTHETIC. The build marks any source that used
seed data, and the site shows a banner until every source is live.

Files written to data/raw/seed/:
  UK-HPI-full-file.csv   UK HPI full-file layout (London region + 33 boroughs)
  pp-YYYY.csv            Price Paid Data layout: 16 columns, no header
  boe_<SERIES>.csv       Bank of England IADB CSV layout ("DATE,<code>")
"""
from __future__ import annotations

import uuid
from pathlib import Path

import numpy as np
import pandas as pd

from boroughs import BOROUGHS, LONDON_REGION_CODE

RNG = np.random.default_rng(20261212)

# name -> (approx. average price late 2026 in GBP, share of sales that are flats,
#          a few outward postcodes used to make realistic-looking addresses)
BOROUGH_PROFILE = {
    "City of London": (820_000, 0.97, ["EC1A", "EC2Y", "EC4A"]),
    "Barking and Dagenham": (345_000, 0.40, ["IG11", "RM8", "RM9", "RM10"]),
    "Barnet": (590_000, 0.50, ["N3", "N12", "NW4", "NW7", "EN5"]),
    "Bexley": (410_000, 0.30, ["DA5", "DA6", "DA7", "DA15"]),
    "Brent": (530_000, 0.60, ["NW2", "NW6", "NW10", "HA9", "HA0"]),
    "Bromley": (500_000, 0.40, ["BR1", "BR2", "BR3", "BR6"]),
    "Camden": (830_000, 0.82, ["NW1", "NW3", "NW5", "WC1N"]),
    "Croydon": (390_000, 0.50, ["CR0", "CR2", "CR7", "SE25"]),
    "Ealing": (520_000, 0.58, ["W5", "W13", "W7", "UB6"]),
    "Enfield": (430_000, 0.45, ["EN1", "EN2", "N9", "N21"]),
    "Greenwich": (440_000, 0.60, ["SE10", "SE3", "SE9", "SE18"]),
    "Hackney": (600_000, 0.85, ["E5", "E8", "E9", "N16"]),
    "Hammersmith and Fulham": (740_000, 0.78, ["W6", "W12", "W14", "SW6"]),
    "Haringey": (580_000, 0.70, ["N4", "N8", "N10", "N15", "N17"]),
    "Harrow": (500_000, 0.42, ["HA1", "HA2", "HA3", "HA5"]),
    "Havering": (400_000, 0.30, ["RM1", "RM2", "RM11", "RM12"]),
    "Hillingdon": (440_000, 0.40, ["UB8", "UB10", "HA4", "UB3"]),
    "Hounslow": (450_000, 0.55, ["TW3", "TW4", "TW7", "W4"]),
    "Islington": (700_000, 0.88, ["N1", "N5", "N7", "EC1V"]),
    "Kensington and Chelsea": (1_250_000, 0.85, ["SW3", "SW5", "SW7", "W8", "W11"]),
    "Kingston upon Thames": (520_000, 0.48, ["KT1", "KT2", "KT3", "KT6"]),
    "Lambeth": (560_000, 0.80, ["SW2", "SW4", "SW9", "SE11", "SE27"]),
    "Lewisham": (450_000, 0.65, ["SE4", "SE6", "SE13", "SE23"]),
    "Merton": (560_000, 0.50, ["SW19", "SW20", "CR4", "SM4"]),
    "Newham": (400_000, 0.65, ["E6", "E7", "E13", "E15", "E16"]),
    "Redbridge": (470_000, 0.40, ["IG1", "IG2", "IG4", "E18"]),
    "Richmond upon Thames": (760_000, 0.50, ["TW1", "TW9", "TW10", "SW14"]),
    "Southwark": (560_000, 0.83, ["SE1", "SE5", "SE15", "SE22"]),
    "Sutton": (420_000, 0.42, ["SM1", "SM2", "SM3", "SM5"]),
    "Tower Hamlets": (480_000, 0.92, ["E1", "E2", "E3", "E14"]),
    "Waltham Forest": (500_000, 0.50, ["E4", "E10", "E11", "E17"]),
    "Wandsworth": (680_000, 0.70, ["SW11", "SW12", "SW15", "SW18"]),
    "Westminster": (1_000_000, 0.90, ["W1G", "W2", "SW1V", "NW8"]),
}

STREETS = ["HIGH STREET", "CHURCH ROAD", "PARK AVENUE", "STATION ROAD", "VICTORIA ROAD",
           "GROVE ROAD", "MILL LANE", "ALBERT ROAD", "QUEENS ROAD", "KINGS ROAD",
           "MANOR ROAD", "GREEN LANE", "NEW ROAD", "THE AVENUE", "ELM GROVE"]

SEED_END = pd.Timestamp("2026-09-01")   # last month of seed data


def _london_log_index(months: pd.DatetimeIndex) -> np.ndarray:
    """Stylised London price path (log, annual growth by era). Synthetic."""
    eras = [  # (start, annual growth)
        ("1995-01", 0.10), ("2004-06", 0.06), ("2007-10", -0.13), ("2009-04", 0.07),
        ("2014-01", 0.12), ("2016-07", 0.00), ("2020-07", 0.04), ("2022-10", -0.02),
        ("2025-07", -0.035),
    ]
    starts = [pd.Timestamp(s) for s, _ in eras]
    g = np.zeros(len(months))
    for i, m in enumerate(months):
        rate = [r for s, (_, r) in zip(starts, eras) if m >= s][-1]
        g[i] = rate / 12
    return np.cumsum(g)


def write_hpi(out: Path) -> None:
    months = pd.date_range("1995-01-01", SEED_END, freq="MS")
    base = _london_log_index(months)
    season = 0.012 * np.sin(2 * np.pi * (months.month.values - 4) / 12)
    rows = []
    for code, name, _ in BOROUGHS:
        p26, flat_share, _ = BOROUGH_PROFILE[name]
        beta = RNG.uniform(0.85, 1.2)
        idio = np.cumsum(RNG.normal(0, 0.006, len(months)))
        idio -= np.linspace(0, idio[-1], len(months))  # keep end level on target
        logp = beta * (base - base[-1]) + idio + season + np.log(p26)
        price = np.exp(logp + RNG.normal(0, 0.004, len(months)))
        vol = np.maximum(5, RNG.poisson(200_000 * p26 ** -0.5, len(months)))
        if name == "City of London":
            vol = np.maximum(1, vol // 8)
        rows.append(pd.DataFrame({
            "Date": months.strftime("%d/%m/%Y"), "RegionName": name, "AreaCode": code,
            "AveragePrice": price.round(0), "SalesVolume": vol,
            "DetachedPrice": (price * 2.1).round(0), "SemiDetachedPrice": (price * 1.35).round(0),
            "TerracedPrice": (price * 1.1).round(0), "FlatPrice": (price * 0.82).round(0),
        }))
    df = pd.concat(rows)
    lon = df.groupby("Date", sort=False).agg(
        AveragePrice=("AveragePrice", "median"), SalesVolume=("SalesVolume", "sum"),
        DetachedPrice=("DetachedPrice", "median"), SemiDetachedPrice=("SemiDetachedPrice", "median"),
        TerracedPrice=("TerracedPrice", "median"), FlatPrice=("FlatPrice", "median")).reset_index()
    lon["RegionName"], lon["AreaCode"] = "London", LONDON_REGION_CODE
    df = pd.concat([df, lon])
    d = pd.to_datetime(df["Date"], dayfirst=True)
    base = df[d == "2023-01-01"].set_index("AreaCode")["AveragePrice"]
    df["Index"] = (100 * df["AveragePrice"] / df["AreaCode"].map(base)).round(2)
    df["12m%Change"] = df.groupby("AreaCode")["AveragePrice"].pct_change(12).mul(100).round(2)
    df.to_csv(out / "UK-HPI-full-file.csv", index=False)


def write_ppd(out: Path, years=(2022, 2023, 2024, 2025, 2026)) -> None:
    hpi = pd.read_csv(out / "UK-HPI-full-file.csv")
    hpi["Date"] = pd.to_datetime(hpi["Date"], dayfirst=True)
    fx_cache = {}
    for year in years:
        recs = []
        for code, name, ppd_name in BOROUGHS:
            p26, flat_share, outcodes = BOROUGH_PROFILE[name]
            h = hpi[(hpi.AreaCode == code) & (hpi.Date.dt.year == year)]
            if name not in fx_cache:  # location effects persist across years
                fx_cache[name] = ({(oc, s): RNG.normal(0, 0.12) for oc in outcodes for s in range(1, 10)},
                                  {(oc, st): RNG.normal(0, 0.08) for oc in outcodes for st in STREETS})
            sector_fx, street_fx = fx_cache[name]
            for _, r in h.iterrows():
                n = max(1, int(r.SalesVolume * 0.35))
                ptype = RNG.choice(["F", "T", "S", "D"], n,
                                   p=[flat_share, (1 - flat_share) * .55, (1 - flat_share) * .33, (1 - flat_share) * .12])
                tmult = pd.Series(ptype).map({"F": 0.80, "T": 1.10, "S": 1.40, "D": 2.20}).values
                oc = RNG.choice(outcodes, n)
                sec = RNG.integers(1, 10, n)
                st = RNG.choice(STREETS, n)
                new = RNG.random(n) < np.where(ptype == "F", 0.12, 0.03)
                fx = np.array([sector_fx[(a, b)] + street_fx[(a, c)] for a, b, c in zip(oc, sec, st)])
                noise = RNG.standard_t(6, n) * 0.14
                price = r.AveragePrice * tmult * np.exp(fx + noise + 0.08 * new)
                price = (np.round(price / 500) * 500).astype(int)
                day = RNG.integers(1, 28, n)
                for i in range(n):
                    recs.append([
                        "{" + str(uuid.UUID(int=int(RNG.integers(0, 2**63)) << 64 | int(RNG.integers(0, 2**63)))).upper() + "}",
                        price[i], f"{r.Date:%Y-%m}-{day[i]:02d} 00:00", f"{oc[i]} {sec[i]}{RNG.choice(list('ABDEFGHJLNPQRSTUWXYZ'))}{RNG.choice(list('ABDEFGHJLNPQRSTUWXYZ'))}",
                        ptype[i], "Y" if new[i] else "N", "L" if ptype[i] == "F" else ("F" if RNG.random() < .9 else "L"),
                        str(RNG.integers(1, 200)), f"FLAT {RNG.integers(1, 40)}" if ptype[i] == "F" else "",
                        st[i], "", "LONDON", ppd_name, "GREATER LONDON", "A", "A"])
        pd.DataFrame(recs).to_csv(out / f"pp-{year}.csv", header=False, index=False)


def write_boe(out: Path) -> None:
    months = pd.date_range("1995-01-31", SEED_END + pd.offsets.MonthEnd(0), freq="ME")
    # stylised policy-rate path, synthetic
    knots = {"1995-01": 6.25, "2000-01": 5.75, "2003-07": 3.5, "2007-07": 5.75, "2009-03": 0.5,
             "2016-08": 0.25, "2018-08": 0.75, "2020-03": 0.1, "2021-12": 0.25, "2023-08": 5.25,
             "2024-08": 5.0, "2025-02": 4.5, "2025-08": 4.0, "2026-02": 3.75, "2026-09": 3.5}
    k = pd.Series(knots)
    k.index = pd.to_datetime(k.index) + pd.offsets.MonthEnd(0)
    bank = k.reindex(months).ffill().bfill()
    series = {
        "IUMABEDR": bank,
        "IUMBV34": bank + 1.1 + RNG.normal(0, .05, len(months)),   # 2y fixed 75% LTV
        "IUMB482": bank + 1.7 + RNG.normal(0, .05, len(months)),   # 2y fixed 90% LTV
        "IUMBV42": bank + 1.2 + RNG.normal(0, .05, len(months)),   # 5y fixed 75% LTV
        "IUMTLMV": bank + 3.6 + RNG.normal(0, .03, len(months)),   # SVR
        "LPMVTVX": pd.Series(np.clip(RNG.normal(70_000, 9_000, len(months)), 30_000, 120_000).round(-2), months),
    }
    for code, s in series.items():
        pd.DataFrame({"DATE": s.index.strftime("%d %b %Y"), code: np.round(s.values, 4)}).to_csv(
            out / f"boe_{code}.csv", index=False)


def main(root: Path) -> None:
    out = root / "data" / "raw" / "seed"
    out.mkdir(parents=True, exist_ok=True)
    write_hpi(out)
    write_ppd(out)
    write_boe(out)
    print("seed written to", out)


if __name__ == "__main__":
    main(Path(__file__).resolve().parents[1])
