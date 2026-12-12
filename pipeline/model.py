"""Pricing function: what should this home have sold for?

Approach (hedonic model + gradient boosting):
1. Index every sale to the latest month with its borough's UK HPI, so all
   prices are in "today's money". This removes the market trend.
2. Describe each sale by what Price Paid Data knows: borough, property type,
   new build, tenure, whether it has a flat/unit number, and location at three
   levels (postcode district, postcode sector, street). Locations are
   target-encoded: the smoothed average premium/discount of past sales there,
   relative to the borough x property-type average.
3. Fit a gradient-boosted tree model on log(indexed price), using 5-fold
   OUT-OF-FOLD predictions so every sale is scored by a model that never saw it.
4. residual = log(indexed price) - prediction. A sale with residual -0.15 sold
   about 14% below comparable homes.

Limits, stated plainly: Price Paid Data has no floor area, bedrooms or
condition, so a negative residual often means "smaller or in worse condition"
rather than a bargain. The output is a screening list, not a buy signal.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sklearn.model_selection import KFold

TE_LEVELS = [("district", 30), ("sector", 20), ("street_key", 8)]
BASE_FEATURES = ["borough_code", "ptype_code", "is_new", "leasehold", "has_saon"]
FEATURES = BASE_FEATURES + [f"te_{lvl}" for lvl, _ in TE_LEVELS] + [f"n_{lvl}" for lvl, _ in TE_LEVELS]
PTYPES = {"F": 0, "T": 1, "S": 2, "D": 3}


def index_to_latest(sales: pd.DataFrame, hpi: pd.DataFrame) -> pd.Series:
    """log factor that moves each sale's price to the latest HPI month."""
    idx = hpi.pivot_table(index="date", columns="RegionName", values="AveragePrice")
    idx = idx.reindex(pd.date_range(idx.index.min(), max(idx.index.max(), sales["month"].max()), freq="MS")).ffill()
    latest = idx.iloc[-1]
    lookup = np.log(latest) - np.log(idx)  # rows: month, cols: borough
    stacked = lookup.stack().rename("f").reset_index()
    stacked.columns = ["month", "borough", "f"]
    return sales[["month", "borough"]].merge(stacked, on=["month", "borough"], how="left")["f"].fillna(0).values


def _target_encode(train: pd.DataFrame, apply: pd.DataFrame, col: str, k: float, y: str = "t"):
    """Smoothed mean of the within-(borough, type) residual t, shrunk toward 0."""
    g = train.groupby(col)[y].agg(["sum", "count"])
    s = apply[col].map(g["sum"]).fillna(0)
    n = apply[col].map(g["count"]).fillna(0)
    return (s / (n + k)).values, n.values


def prepare(sales: pd.DataFrame, hpi: pd.DataFrame) -> pd.DataFrame:
    df = sales.copy()
    df["month"] = pd.to_datetime(df["month"])
    df["log_factor"] = index_to_latest(df, hpi)
    df["y"] = np.log(df["price"]) + df["log_factor"]
    df["indexed_price"] = np.exp(df["y"])
    df["street_key"] = df["district"] + "|" + df["street"]
    cats = sorted(df["borough"].unique())
    df["borough_code"] = df["borough"].map({b: i for i, b in enumerate(cats)})
    df["ptype_code"] = df["ptype"].map(PTYPES)
    df["is_new"] = df["is_new"].astype(int)
    df["leasehold"] = (df["tenure"] == "L").astype(int)
    df["has_saon"] = df["has_saon"].astype(int)
    return df.reset_index(drop=True)


def _model():
    return HistGradientBoostingRegressor(
        max_iter=500, learning_rate=0.06, max_leaf_nodes=48, min_samples_leaf=40,
        l2_regularization=1.0, categorical_features=[0, 1], early_stopping=True,
        validation_fraction=0.1, random_state=7)


def fit_oof(df: pd.DataFrame, folds: int = 5, seed: int = 7):
    pred = np.zeros(len(df))
    kf = KFold(folds, shuffle=True, random_state=seed)
    last = None
    for tr, va in kf.split(df):
        a, b = df.iloc[tr].copy(), df.iloc[va].copy()
        # location signal = price relative to the borough x property-type average
        a["t"] = a["y"] - a.groupby(["borough", "ptype"])["y"].transform("mean")
        # encodings for the training part are themselves out-of-fold (inner split)
        inner = KFold(4, shuffle=True, random_state=seed)
        for lvl, k in TE_LEVELS:
            a[f"te_{lvl}"], a[f"n_{lvl}"] = 0.0, 0.0
            for itr, iva in inner.split(a):
                te, n = _target_encode(a.iloc[itr], a.iloc[iva], lvl, k)
                a.iloc[iva, a.columns.get_loc(f"te_{lvl}")] = te
                a.iloc[iva, a.columns.get_loc(f"n_{lvl}")] = n
            b[f"te_{lvl}"], b[f"n_{lvl}"] = _target_encode(a, b, lvl, k)
        m = _model().fit(a[FEATURES], a["y"])
        pred[va] = m.predict(b[FEATURES])
        last = (m, b)
    return pred, last


def evaluate(df: pd.DataFrame) -> dict:
    ape = np.abs(np.exp(df["pred"] - df["y"]) - 1)
    base = df.groupby(["borough", "ptype"])["y"].transform("median")
    ape_base = np.abs(np.exp(base - df["y"]) - 1)
    ss_res = ((df["y"] - df["pred"]) ** 2).sum()
    ss_tot = ((df["y"] - df["y"].mean()) ** 2).sum()
    by_type = {t: round(float(np.median(ape[df["ptype"] == t])), 4) for t in PTYPES if (df["ptype"] == t).any()}
    return {
        "n_sales": int(len(df)),
        "mdape": round(float(np.median(ape)), 4),
        "within_10pct": round(float((ape < 0.10).mean()), 4),
        "within_20pct": round(float((ape < 0.20).mean()), 4),
        "r2_log": round(float(1 - ss_res / ss_tot), 4),
        "baseline_mdape": round(float(np.median(ape_base)), 4),
        "baseline_desc": "median indexed price of the same borough and property type",
        "mdape_by_type": by_type,
    }


def importance(last, n: int = 15000) -> list[dict]:
    m, b = last
    s = b.sample(min(n, len(b)), random_state=1)
    r = permutation_importance(m, s[FEATURES], s["y"], n_repeats=3, random_state=1,
                               scoring="neg_mean_absolute_error")
    labels = {"borough_code": "Borough", "ptype_code": "Property type", "is_new": "New build",
              "leasehold": "Leasehold", "has_saon": "Has flat/unit number",
              "te_district": "Postcode district level", "te_sector": "Postcode sector level",
              "te_street_key": "Street level", "n_district": "District sales count",
              "n_sector": "Sector sales count", "n_street_key": "Street sales count"}
    out = [{"feature": labels[f], "importance": round(float(v), 5)} for f, v in zip(FEATURES, r.importances_mean)]
    return sorted(out, key=lambda d: -d["importance"])


def run(sales: pd.DataFrame, hpi: pd.DataFrame):
    df = prepare(sales, hpi)
    df["pred"], last = fit_oof(df)
    df["residual"] = df["y"] - df["pred"]
    df["model_value"] = np.exp(df["pred"])
    metrics = evaluate(df)
    metrics["importance"] = importance(last)
    return df, metrics
