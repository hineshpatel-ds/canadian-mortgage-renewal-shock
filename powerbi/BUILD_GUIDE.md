# Power BI Build Guide — Canadian Mortgage Renewal Shock

Power BI Desktop is now installed on this machine. This guide rebuilds the
same analysis as the Streamlit dashboard, as a `.pbix` report. It should take
20-30 minutes end to end. Data lives in `powerbi/data/*.csv` (re-generated
any time by running `powerbi/export_for_powerbi.py`).

## 1. Import the data

1. Open **Power BI Desktop**.
2. **Get Data → Text/CSV**, and import every file in `powerbi/data/`:
   `dim_date`, `dim_region`, `fact_rates`, `fact_mortgage_originations`,
   `fact_household_debt`, `fact_mortgage_debt_outstanding`,
   `fact_housing_price_index`, `fact_payment_shock`,
   `fact_regional_risk_score`, `fact_rate_forecast`,
   `fact_debt_service_forecast`. (Select all 11 files at once in the file
   picker — Power BI will load each as its own table.)
3. Click **Transform Data** first (not straight to Load) and check each
   table's column types:
   - `full_date` / `date_key` columns → confirm `full_date` is typed as
     **Date**, `date_key` as **Whole Number**.
   - `*_pct`, `*_millions`, `*_payment` columns → **Decimal Number**.
   - Power BI usually infers these correctly from the CSV, but double check
     `dim_date.full_date` specifically since a wrong type breaks the
     relationships in step 2.
4. **Close & Apply**.

## 2. Build the star-schema relationships (Model view)

This mirrors `warehouse/schema.sql` exactly. Go to **Model view** (left rail)
and drag to create each relationship, all **one-to-many, single direction**,
from `dim_date`/`dim_region` (the "one" side) to each fact table's
`date_key`/`region_key` (the "many" side):

| From | To |
|---|---|
| `dim_date[date_key]` | `fact_rates[date_key]` |
| `dim_date[date_key]` | `fact_mortgage_originations[date_key]` |
| `dim_date[date_key]` | `fact_household_debt[date_key]` |
| `dim_date[date_key]` | `fact_mortgage_debt_outstanding[date_key]` |
| `dim_date[date_key]` | `fact_housing_price_index[date_key]` |
| `dim_date[date_key]` | `fact_payment_shock[date_key]` |
| `dim_date[date_key]` | `fact_rate_forecast[date_key]` |
| `dim_date[date_key]` | `fact_debt_service_forecast[date_key]` |
| `dim_region[region_key]` | `fact_housing_price_index[region_key]` |
| `dim_region[region_key]` | `fact_regional_risk_score[region_key]` |

## 3. Add DAX measures

Right-click `fact_rates` → **New measure**, and add these (adjust the home
table per measure as noted):

DAX doesn't allow `CALCULATE(...)` nested directly inside another
`CALCULATE`'s boolean filter arguments — compute the max date in a `VAR`
first, then reference that variable in the filter:

```dax
-- on fact_rates
Latest 5yr Mortgage Rate =
VAR MaxDateKey =
    CALCULATE(MAX(fact_rates[date_key]), ALLSELECTED(fact_rates))
RETURN
    CALCULATE(
        MAX(fact_rates[rate_pct]),
        fact_rates[series_label] = "Conventional mortgage rate, 5-year",
        fact_rates[date_key] = MaxDateKey
    )

-- on fact_payment_shock
Latest Payment Shock % =
VAR MaxDateKey =
    CALCULATE(MAX(fact_payment_shock[date_key]), ALLSELECTED(fact_payment_shock))
RETURN
    CALCULATE(MAX(fact_payment_shock[shock_pct]), fact_payment_shock[date_key] = MaxDateKey)

Latest Origination Payment =
VAR MaxDateKey =
    CALCULATE(MAX(fact_payment_shock[date_key]), ALLSELECTED(fact_payment_shock))
RETURN
    CALCULATE(MAX(fact_payment_shock[origination_payment]), fact_payment_shock[date_key] = MaxDateKey)

Latest Renewal Payment =
VAR MaxDateKey =
    CALCULATE(MAX(fact_payment_shock[date_key]), ALLSELECTED(fact_payment_shock))
RETURN
    CALCULATE(MAX(fact_payment_shock[renewal_payment]), fact_payment_shock[date_key] = MaxDateKey)

-- on fact_household_debt
Latest Debt Service Ratio =
VAR MaxDateKey =
    CALCULATE(
        MAX(fact_household_debt[date_key]),
        fact_household_debt[metric] = "debt_service_ratio",
        fact_household_debt[seasonal_adjustment] = "seasonally_adjusted",
        ALLSELECTED(fact_household_debt)
    )
RETURN
    CALCULATE(
        MAX(fact_household_debt[value_pct]),
        fact_household_debt[metric] = "debt_service_ratio",
        fact_household_debt[seasonal_adjustment] = "seasonally_adjusted",
        fact_household_debt[date_key] = MaxDateKey
    )
```

## 4. Build the report pages

**Page 1 — Overview**
- Four **Card** visuals across the top: `Latest 5yr Mortgage Rate`,
  `Latest Payment Shock %`, `Latest Origination Payment` +
  `Latest Renewal Payment` (side by side), `Latest Debt Service Ratio`.
- **Line chart**: X = `dim_date[full_date]`, Y = `fact_rates[rate_pct]`,
  Legend = `fact_rates[series_label]`. This reproduces the rate-trend chart.
- **Horizontal bar chart**: X = `fact_regional_risk_score[risk_score]`,
  Y = `dim_region[region_name]`, sorted descending — the provincial risk
  ranking. Use **Conditional formatting → Data bars** or a diverging color
  scale on the bar color for the same red/green read as the Streamlit
  version.

**Page 2 — Payment shock & debt trend**
- **Line chart**: X = `dim_date[full_date]`, Y = `fact_payment_shock[shock_pct]`.
  Add a constant **0 line**: Format pane → X-axis → *no built-in zero-line
  option in Power BI line charts*, so instead add a reference line via
  **Analytics pane → Y-Axis constant line** at value 0.
- **Line chart**: X = `dim_date[full_date]`, Y = `fact_household_debt[value_pct]`
  (filtered to `metric = "debt_service_ratio"`, `seasonal_adjustment =
  "seasonally_adjusted"`), with a second series from
  `fact_debt_service_forecast[forecast_pct]` on the same date axis to show
  actual vs. forecast.

**Page 3 — Mortgage originations**
- **Stacked area chart**: X = `dim_date[full_date]`,
  Y = `fact_mortgage_originations[funds_advanced_millions]`,
  Legend = `fact_mortgage_originations[rate_type]`, filtered to
  `insurance_type = "uninsured"`.

## 5. Save

**File → Save As** → `powerbi/mortgage_renewal_shock.pbix`.

## Refreshing with new data

1. Re-run the pipeline (`etl/fetch_boc.py` → `etl/fetch_statcan.py` →
   `etl/transform_load.py` → `analysis/risk_score.py` →
   `analysis/forecast.py`).
2. Re-run `powerbi/export_for_powerbi.py` to regenerate the CSVs.
3. In Power BI Desktop, **Home → Refresh**.
