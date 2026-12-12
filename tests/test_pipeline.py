"""Parser and model sanity checks against the synthetic seed files (no network needed)."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import seed  # noqa: E402
import sources  # noqa: E402
from boroughs import BOROUGHS  # noqa: E402

SEED = ROOT / "data" / "raw" / "seed"


@pytest.fixture(scope="session", autouse=True)
def seed_files():
    if not (SEED / "UK-HPI-full-file.csv").exists():
        seed.main(ROOT)


def test_hpi_has_all_boroughs():
    hpi = sources.load_hpi(SEED / "UK-HPI-full-file.csv")
    assert {c for c, _, _ in BOROUGHS} <= set(hpi["AreaCode"])
    assert hpi["AveragePrice"].gt(0).all()


def test_ppd_maps_every_row_to_a_borough():
    ppd = sources.load_ppd(sorted(SEED.glob("pp-*.csv")))
    assert len(ppd) > 1000
    assert ppd["borough"].notna().all()
    assert ppd["price"].gt(0).all()


def test_boe_parses_monthly_series():
    boe = sources.load_boe({c: SEED / f"boe_{c}.csv" for c in sources.BOE_SERIES})
    assert list(boe.columns) == list(sources.BOE_SERIES)
    assert boe.index.is_monotonic_increasing
    assert boe["IUMABEDR"].between(0, 20).all()


def test_seasonal_factors_sum_to_about_zero():
    import analytics
    hpi = sources.load_hpi(SEED / "UK-HPI-full-file.csv")
    s = hpi[hpi["RegionName"] == "Camden"].set_index("date")["AveragePrice"]
    f = analytics.seasonal_factors(s)
    assert len(f) == 12 and abs(np.mean(f)) < 0.05
