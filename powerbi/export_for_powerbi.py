"""
Export the warehouse's tables to CSV for import into Power BI Desktop
(Power BI has no native SQLite connector without a separate ODBC driver,
so plain CSV import is the friction-free path).

Re-run this any time the warehouse is rebuilt, then hit Refresh in Power BI.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "warehouse" / "warehouse.db"
OUT_DIR = Path(__file__).resolve().parent / "data"
OUT_DIR.mkdir(parents=True, exist_ok=True)

TABLES = [
    "dim_date",
    "dim_region",
    "fact_rates",
    "fact_mortgage_originations",
    "fact_household_debt",
    "fact_mortgage_debt_outstanding",
    "fact_housing_price_index",
    "fact_payment_shock",
    "fact_regional_risk_score",
    "fact_rate_forecast",
    "fact_debt_service_forecast",
]


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    try:
        for table in TABLES:
            df = pd.read_sql(f"select * from {table}", conn)
            out_path = OUT_DIR / f"{table}.csv"
            df.to_csv(out_path, index=False)
            print(f"  {table}: {len(df)} rows -> {out_path.name}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
