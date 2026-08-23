# Canadian Mortgage Renewal Shock & Household Debt Risk

A portfolio project analyzing a live, real risk facing Canadian banks right now:
hundreds of thousands of mortgages originated during the 2020-2022 ultra-low-rate
period are renewing today at much higher rates ("payment shock"). This project
pulls real public data (no simulated numbers), builds a small SQL data warehouse,
models the payment shock and near-term forecast, and presents the findings in an
interactive dashboard and a stakeholder-ready slide deck.

Built as a demonstration of the SQL / ETL / data-warehousing / Python / statistical
modeling / visualization / stakeholder-communication skillset for a bank
analytics role.

## Screenshots

**Rate trends, forecast, and provincial risk ranking:**

![Dashboard overview](docs/screenshots/dashboard_overview.png)

**Payment shock, debt service ratio forecast, and mortgage originations mix:**

![Dashboard detail](docs/screenshots/dashboard_detail.png)

## Data sources (both free, public, no API key required)

- **Bank of Canada Valet API** — policy interest rate, prime rate, posted 5-year
  conventional mortgage rate, estimated 5-year variable mortgage rate.
- **Statistics Canada Web Data Service (WDS)** — four tables:
  - `10-10-0006-02` mortgage funds advanced & rates, by insured/uninsured and rate term
  - `11-10-0065-01` household debt service ratios
  - `10-10-0134-01` chartered bank residential mortgage debt outstanding
  - `18-10-0205-01` new housing price index, by province

## Pipeline

```
etl/fetch_boc.py        -> data/raw/boc_*.json           (Bank of Canada pull)
etl/fetch_statcan.py    -> data/raw/statcan_*.csv         (StatCan pull)
etl/transform_load.py   -> warehouse/warehouse.db          (SQLite star schema)
analysis/risk_score.py  -> fact_payment_shock,
                            fact_regional_risk_score        (derived analysis)
analysis/forecast.py    -> fact_rate_forecast,
                            fact_debt_service_forecast       (ARIMA(1,1,1) forecasts)
dashboard/app.py                                             (Streamlit + Plotly)
reports/stakeholder_summary.py -> reports/stakeholder_summary.pptx
powerbi/export_for_powerbi.py -> powerbi/data/*.csv           (Power BI import)
```

### Power BI

The JD lists Tableau/Power BI explicitly, so the same analysis is also
rebuildable as a native `.pbix` report: `powerbi/export_for_powerbi.py`
exports every warehouse table to CSV, and `powerbi/BUILD_GUIDE.md` is a
step-by-step guide (relationships, DAX measures, report pages) for
reconstructing the star schema and charts in Power BI Desktop.

### Warehouse schema (`warehouse/schema.sql`)

Star schema in SQLite: `dim_date`, `dim_region` (Canada + 10 provinces), and fact
tables for rates, mortgage originations, household debt, mortgage debt
outstanding, housing price index, plus three derived fact tables (payment
shock, regional risk score, and the two forecasts).

### Key methodology notes

- **Payment shock**: computed on a representative $400,000, 25-year-amortization
  mortgage, comparing the posted 5-year conventional mortgage rate available
  5 years before each renewal date against the rate at renewal. Canadian
  mortgages compound semi-annually by convention, so the posted annual rate is
  converted to an effective monthly rate before computing the payment
  (`analysis/risk_score.py:canadian_mortgage_payment`).
- **Regional risk score**: StatCan's mortgage-rate and debt-service-ratio
  tables are only published at the national level, so there is no direct
  provincial debt exposure series. As a proxy, the risk score combines how
  much new-housing prices ran up during the 2020-2022 low-rate window with
  how much they're still rising now — regions with the biggest run-up plus
  continued momentum are assumed to carry the largest, most recently
  originated mortgages, and therefore the greatest renewal-shock exposure.
  This is a stated assumption, not a directly observed debt figure.
- **Forecasts**: ARIMA(1,1,1) with an 80% confidence interval, chosen for
  robustness and interpretability over a more complex model — the forecast
  is a supporting data point for the risk narrative, not the centerpiece.

## Running it

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

.venv\Scripts\python etl\fetch_boc.py
.venv\Scripts\python etl\fetch_statcan.py
.venv\Scripts\python etl\transform_load.py
.venv\Scripts\python analysis\risk_score.py
.venv\Scripts\python analysis\forecast.py
.venv\Scripts\python reports\stakeholder_summary.py

.venv\Scripts\streamlit run dashboard\app.py
```

The dashboard opens at `http://localhost:8501`. The stakeholder deck is written
to `reports/stakeholder_summary.pptx`.

## Reproducing with fresh data

Re-running the two `fetch_*.py` scripts pulls the latest published observations
from both APIs; re-running `transform_load.py`, `risk_score.py`, and
`forecast.py` rebuilds the warehouse and all derived numbers from that fresh
pull — the whole pipeline is idempotent and safe to re-run end to end.
