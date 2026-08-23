"""
Clean the raw Bank of Canada + StatCan pulls in data/raw/, resample everything
to a common monthly grain, and load into the SQLite star-schema warehouse
defined in warehouse/schema.sql.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
WAREHOUSE_DIR = ROOT / "warehouse"
DB_PATH = WAREHOUSE_DIR / "warehouse.db"
SCHEMA_PATH = WAREHOUSE_DIR / "schema.sql"

PROVINCES = [
    "Newfoundland and Labrador",
    "Prince Edward Island",
    "Nova Scotia",
    "New Brunswick",
    "Quebec",
    "Ontario",
    "Manitoba",
    "Saskatchewan",
    "Alberta",
    "British Columbia",
]

BOC_SERIES_FILES = {
    "V39079": ("boc_policy_rate.json", "Policy interest rate (target overnight rate)"),
    "V80691311": ("boc_prime_rate.json", "Chartered bank prime rate"),
    "V80691335": ("boc_conventional_mortgage_5yr.json", "Conventional mortgage rate, 5-year"),
    "BROKER_AVERAGE_5YR_VRM": ("boc_variable_mortgage_5yr_est.json", "Estimated variable mortgage rate, 5-year"),
}


def date_key(ts: pd.Timestamp) -> int:
    return ts.year * 10000 + ts.month * 100 + 1


def month_start(ts: pd.Timestamp) -> pd.Timestamp:
    return pd.Timestamp(year=ts.year, month=ts.month, day=1)


def load_boc_rates() -> pd.DataFrame:
    frames = []
    for series_code, (filename, label) in BOC_SERIES_FILES.items():
        payload = json.loads((RAW_DIR / filename).read_text(encoding="utf-8"))
        rows = []
        for obs in payload.get("observations", []):
            val = obs.get(series_code, {}).get("v")
            if val is None:
                continue
            rows.append({"date": pd.Timestamp(obs["d"]), "rate_pct": float(val)})
        if not rows:
            continue
        df = pd.DataFrame(rows)
        df["month"] = df["date"].apply(month_start)
        # last observation of each month = month-end rate
        monthly = df.sort_values("date").groupby("month", as_index=False).last()
        monthly["series_code"] = series_code
        monthly["series_label"] = label
        frames.append(monthly[["month", "series_code", "series_label", "rate_pct"]])
    out = pd.concat(frames, ignore_index=True)
    out["date_key"] = out["month"].apply(date_key)
    return out.rename(columns={"month": "full_date"})


def classify_mortgage_component(component: str) -> tuple[str, str] | None:
    c = component.lower()
    if "funds advanced" not in c or "residential mortgages" not in c:
        return None
    if "insured" in c and "uninsured" not in c:
        insurance = "insured"
    elif "uninsured" in c:
        insurance = "uninsured"
    else:
        return None

    if c.startswith("variable rate"):
        rate_type = "variable"
    elif "less than 1" in c:
        rate_type = "fixed_lt1y"
    elif "1  to less than 3" in c or "1 to less than 3" in c:
        rate_type = "fixed_1to3y"
    elif "3 to less than 5" in c:
        rate_type = "fixed_3to5y"
    elif "5 years and more" in c or "5 years and over" in c:
        rate_type = "fixed_5y_plus"
    else:
        return None
    return insurance, rate_type


def load_mortgage_originations() -> pd.DataFrame:
    df = pd.read_csv(RAW_DIR / "statcan_mortgage_lending_rates.csv")
    df = df.dropna(subset=["VALUE"])
    classified = df["Components"].apply(classify_mortgage_component)
    df = df[classified.notna()].copy()
    df[["insurance_type", "rate_type"]] = pd.DataFrame(classified[classified.notna()].tolist(), index=df.index)

    dollars = df[df["Unit of measure"] == "Dollars"][
        ["REF_DATE", "insurance_type", "rate_type", "VALUE"]
    ].rename(columns={"VALUE": "funds_advanced_millions"})
    rates = df[df["Unit of measure"] == "Interest rate"][
        ["REF_DATE", "insurance_type", "rate_type", "VALUE"]
    ].rename(columns={"VALUE": "avg_interest_rate_pct"})

    merged = pd.merge(dollars, rates, on=["REF_DATE", "insurance_type", "rate_type"], how="outer")
    merged["full_date"] = pd.to_datetime(merged["REF_DATE"], format="%Y-%m")
    merged["date_key"] = merged["full_date"].apply(date_key)
    return merged[["date_key", "full_date", "insurance_type", "rate_type", "funds_advanced_millions", "avg_interest_rate_pct"]]


def load_household_debt() -> pd.DataFrame:
    df = pd.read_csv(RAW_DIR / "statcan_household_debt_service.csv")
    metric_map = {
        "Debt service ratio": "debt_service_ratio",
        "Mortgage debt service ratio": "mortgage_debt_service_ratio",
    }
    seasonal_map = {
        "Seasonally adjusted at annual rates": "seasonally_adjusted",
        "Unadjusted": "unadjusted",
    }
    df = df[df["Estimates"].isin(metric_map.keys())].dropna(subset=["VALUE"]).copy()
    df["metric"] = df["Estimates"].map(metric_map)
    df["seasonal_adjustment"] = df["Seasonal adjustment"].map(seasonal_map)
    df["full_date"] = pd.to_datetime(df["REF_DATE"], format="%Y-%m")
    df["date_key"] = df["full_date"].apply(date_key)
    df = df.rename(columns={"VALUE": "value_pct"})
    return df[["date_key", "full_date", "seasonal_adjustment", "metric", "value_pct"]]


def load_mortgage_debt_outstanding() -> pd.DataFrame:
    df = pd.read_csv(RAW_DIR / "statcan_mortgage_loans_outstanding.csv")
    mask = (
        (df["Mortgages"] == "Mortgages in Canada outstanding")
        & (df["Increases and decreases"] == "Total, increases and decreases")
        & (df["Type of mortgage"].isin(["Residential mortgages, insured", "Residential mortgages, uninsured"]))
    )
    df = df[mask].dropna(subset=["VALUE"]).copy()
    df["full_date"] = pd.to_datetime(df["REF_DATE"], format="%Y-%m")
    df["date_key"] = df["full_date"].apply(date_key)
    grouped = df.groupby(["date_key", "full_date"], as_index=False)["VALUE"].sum()
    return grouped.rename(columns={"VALUE": "value_millions"})[["date_key", "full_date", "value_millions"]]


def load_housing_price_index() -> tuple[pd.DataFrame, pd.DataFrame]:
    df = pd.read_csv(RAW_DIR / "statcan_new_housing_price_index.csv")
    df = df[df["GEO"].isin(["Canada"] + PROVINCES)].dropna(subset=["VALUE"]).copy()
    index_map = {"Total (house and land)": "total", "House only": "house", "Land only": "land"}
    df["index_type"] = df["New housing price indexes"].map(index_map)
    df["full_date"] = pd.to_datetime(df["REF_DATE"], format="%Y-%m")
    df["date_key"] = df["full_date"].apply(date_key)
    df = df.rename(columns={"VALUE": "index_value"})

    regions = ["Canada"] + PROVINCES
    dim_region = pd.DataFrame(
        {
            "region_key": range(len(regions)),
            "region_name": regions,
            "region_type": ["national"] + ["province"] * len(PROVINCES),
        }
    )
    region_lookup = dim_region.set_index("region_name")["region_key"]
    df["region_key"] = df["GEO"].map(region_lookup)

    return df[["date_key", "full_date", "region_key", "index_type", "index_value"]], dim_region


def build_dim_date(*frames: pd.DataFrame) -> pd.DataFrame:
    dates = pd.concat([f[["date_key", "full_date"]] for f in frames], ignore_index=True).drop_duplicates("date_key")
    dates["year"] = dates["full_date"].dt.year
    dates["quarter"] = dates["full_date"].dt.quarter
    dates["month"] = dates["full_date"].dt.month
    dates["full_date"] = dates["full_date"].dt.strftime("%Y-%m-%d")
    return dates.sort_values("date_key")


def main() -> None:
    print("Transforming Bank of Canada rate series...")
    fact_rates = load_boc_rates()

    print("Transforming StatCan mortgage originations...")
    fact_originations = load_mortgage_originations()

    print("Transforming StatCan household debt service ratios...")
    fact_debt = load_household_debt()

    print("Transforming StatCan mortgage debt outstanding...")
    fact_outstanding = load_mortgage_debt_outstanding()

    print("Transforming StatCan new housing price index...")
    fact_hpi, dim_region = load_housing_price_index()

    dim_date = build_dim_date(fact_rates, fact_originations, fact_debt, fact_outstanding, fact_hpi)

    print(f"dim_date: {len(dim_date)} rows | dim_region: {len(dim_region)} rows")
    print(f"fact_rates: {len(fact_rates)} | fact_originations: {len(fact_originations)} | "
          f"fact_debt: {len(fact_debt)} | fact_outstanding: {len(fact_outstanding)} | fact_hpi: {len(fact_hpi)}")

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))

        dim_date.to_sql("dim_date", conn, if_exists="append", index=False)
        dim_region.to_sql("dim_region", conn, if_exists="append", index=False)

        fact_rates[["date_key", "series_code", "series_label", "rate_pct"]].to_sql(
            "fact_rates", conn, if_exists="append", index=False
        )
        fact_originations[["date_key", "insurance_type", "rate_type", "funds_advanced_millions", "avg_interest_rate_pct"]].to_sql(
            "fact_mortgage_originations", conn, if_exists="append", index=False
        )
        fact_debt[["date_key", "seasonal_adjustment", "metric", "value_pct"]].to_sql(
            "fact_household_debt", conn, if_exists="append", index=False
        )
        fact_outstanding[["date_key", "value_millions"]].to_sql(
            "fact_mortgage_debt_outstanding", conn, if_exists="append", index=False
        )
        fact_hpi[["date_key", "region_key", "index_type", "index_value"]].to_sql(
            "fact_housing_price_index", conn, if_exists="append", index=False
        )
        conn.commit()
    finally:
        conn.close()

    print(f"Warehouse loaded at {DB_PATH}")


if __name__ == "__main__":
    main()
