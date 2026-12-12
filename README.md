# London Housing MI

**Live dashboards: [markbrezina.github.io/London-Housing-MI](https://markbrezina.github.io/London-Housing-MI/)**

London house prices, household affordability and mortgage credit risk, built as one management-information product.
A monthly pipeline pulls public HM Land Registry, UK House Price Index and Bank of England data, validates it, models it,
and publishes three dashboards plus a data-quality page to GitHub Pages.

| Dashboard | Question it answers |
| --- | --- |
| [**Real estate**](https://markbrezina.github.io/London-Housing-MI/real-estate.html) | Which boroughs are below their long-run price trend, which months are seasonally cheap, and which recent sales went well below comparable homes? |
| [**Customer**](https://markbrezina.github.io/London-Housing-MI/customer.html) | Given a salary, a deposit and a monthly budget, how much can this household borrow and pay, and which spending changes matter? |
| [**Bank**](https://markbrezina.github.io/London-Housing-MI/bank.html) | What do defaults and losses look like for a book of borrowers like this one under rate, house-price and recession scenarios? |
| [**Data & quality**](https://markbrezina.github.io/London-Housing-MI/data.html) | Where each number comes from, when it was refreshed and which checks it passed. |

![Overview](docs/screenshots/index.png)

## Problem statements

**1. Real estate: trends, seasonality and mispricing.** Track London prices by borough, separate the long-run trend
from seasonal swings, and build a pricing function that values each sale against comparable homes. Sales well below
the model value, in areas trading below trend, are a starting point for finding genuine opportunities.

**2. Customer: affordability and budget.** Start from one household (default £80,000 gross salary and a £30,000
deposit, both adjustable). Work out take-home pay, the lender's limit, stamp duty and fees, and the highest price
that works. Bills, groceries, internet, phone handset finance and other repayments can be added or removed to see how
each changes the budget and the borrowing limit.

**3. Bank: portfolio credit risk.** View a portfolio of similar customers from the lender's side. Simulate Bank Rate,
house prices and recession arrivals, pass rate changes into payments at refix, and measure default rates, expected
loss and tail loss.

![Real estate dashboard](docs/screenshots/real-estate.png)

## How it works

```
GitHub Actions (monthly + on push)
  pipeline/sources.py   download UK HPI full file, Price Paid yearly files (Greater London rows), 6 BoE series
  pipeline/build.py     per-source fallback to seed data, data-quality checks
  sql/*.sql             DuckDB: clean sales, borough-month aggregates, district scorecard
  pipeline/model.py     pricing model, out-of-fold residuals ("mispricing")
  pipeline/analytics.py trend gap, seasonality, momentum; credit-risk calibration
  -> site/data/*.json -> static dashboards (Plotly) -> GitHub Pages
```

**Pricing model.** Each sale is indexed to the latest month with its borough's UK HPI, so prices are in today's money.
A gradient-boosted tree model (`HistGradientBoostingRegressor`) predicts log price from property type, new build,
tenure, flat/unit number, borough, and smoothed location premiums for the postcode district, postcode sector and
street. Every sale is scored **out-of-fold**, so it is valued by a model that never saw it. Accuracy is reported against
a simple baseline (borough × property-type median) on the dashboard.

**Affordability.** England income tax and National Insurance for 2026/27, student loan plans 1 and 2, pension
contributions, first-time-buyer stamp duty relief, an income-multiple cap and a stressed-payment affordability test.
Mortgage rates follow the Bank of England's latest quoted 2-year fixed rates by loan-to-value band.

**Credit risk.** Loans are originated over the last five years at the borough prices and market rates of their month,
then simulated five years forward. Bank Rate follows a Vasicek process fitted to history. House prices follow a
log-normal walk calibrated to the London UK HPI, with borough betas. Recessions arrive as a Poisson process. Default
hazards rise with debt-service-to-income and loan-to-value. The output is the expected loss, the 99th-percentile loss,
expected shortfall, PD by segment and the payment shock at refix.

![Bank dashboard](docs/screenshots/bank.png)

## Honest limits

- Price Paid Data has **no floor area, bedrooms or condition**, so a sale far below the model is often a smaller or
  run-down home. The screen lists completed sales, not homes for sale. Sales more than 60% below the model are
  excluded as likely non-market transactions.
- The credit-risk hazard parameters (base PD, slopes, cure rate, attrition) are **assumptions** in a plausible range
  for UK prime mortgages. Loan-level default data is not public.
- The affordability model is a simplified lender model, not mortgage advice.
- If a source cannot be downloaded, the pipeline uses **synthetic seed data** for that source and every page shows a
  banner until the next successful run. The screenshots above are from the offline seed build.

## Run locally

```bash
pip install -r requirements.txt
python pipeline/build.py            # live data (falls back to seed per source)
python pipeline/build.py --offline  # seed data only
pytest -q
python -m http.server -d site 8000  # open http://localhost:8000
```

## Data sources and licences

- Contains HM Land Registry data © Crown copyright and database right 2026. This data is licensed under the
  [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).
- UK House Price Index: HM Land Registry, ONS, Registers of Scotland and Land & Property Services Northern Ireland (OGL v3.0).
- Bank of England Database (IADB): Bank Rate (IUMABEDR), quoted mortgage rates (IUMBV34, IUMB482, IUMBV42, IUMTLMV),
  mortgage approvals (LPMVTVX).
- Borough boundaries: [radoi90/housequest-data](https://github.com/radoi90/housequest-data), derived from ONS/OS open data.

*Personal portfolio project by [Mark Brezina](https://github.com/MarkBrezina). Not financial or mortgage advice.*
