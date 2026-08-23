"""
Compute two derived analyses from the warehouse and write them back as new
fact tables:

1. fact_payment_shock — for a representative $400k / 25-year-amortization
   mortgage, the monthly-payment change a household renewing today faces
   versus the rate that was available 5 years ago (i.e. when a 5-year fixed
   term originated).
2. fact_regional_risk_score — a composite renewal-risk ranking by province,
   built from how much new-housing prices ran up during the 2020-2022
   ultra-low-rate window (a proxy for how much larger mortgages taken then
   are) plus how much prices are still rising now.

Canadian mortgages compound semi-annually by law/convention, not monthly,
so the posted annual rate is converted to an effective monthly rate before
computing the payment.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

DB_PATH = Path(__file__).resolve().parent.parent / "warehouse" / "warehouse.db"

PRINCIPAL = 400_000
AMORTIZATION_YEARS = 25
RENEWAL_TERM_YEARS = 5


def canadian_mortgage_payment(principal: float, annual_rate_pct: float, amortization_years: int) -> float:
    """Monthly payment for a Canadian mortgage (semi-annual compounding)."""
    semi_annual_rate = annual_rate_pct / 100 / 2
    monthly_rate = (1 + semi_annual_rate) ** (2 / 12) - 1
    n_payments = amortization_years * 12
    if monthly_rate == 0:
        return principal / n_payments
    return principal * monthly_rate / (1 - (1 + monthly_rate) ** -n_payments)


def compute_payment_shock(conn: sqlite3.Connection) -> pd.DataFrame:
    rates = pd.read_sql(
        """
        select d.date_key, d.full_date, r.rate_pct
        from fact_rates r join dim_date d using(date_key)
        where r.series_code = 'V80691335'
        order by d.date_key
        """,
        conn,
        parse_dates=["full_date"],
    )
    rates = rates.set_index("full_date")

    rows = []
    for renewal_date, renewal_row in rates.iterrows():
        origination_date = renewal_date - pd.DateOffset(years=RENEWAL_TERM_YEARS)
        # nearest available origination-rate observation within 45 days
        candidates = rates.index[(rates.index >= origination_date - pd.Timedelta(days=45)) &
                                  (rates.index <= origination_date + pd.Timedelta(days=45))]
        if len(candidates) == 0:
            continue
        nearest = min(candidates, key=lambda d: abs((d - origination_date).days))
        origination_rate = rates.loc[nearest, "rate_pct"]
        renewal_rate = renewal_row["rate_pct"]

        origination_payment = canadian_mortgage_payment(PRINCIPAL, origination_rate, AMORTIZATION_YEARS)
        renewal_payment = canadian_mortgage_payment(PRINCIPAL, renewal_rate, AMORTIZATION_YEARS)
        shock_pct = (renewal_payment - origination_payment) / origination_payment * 100

        rows.append(
            {
                "date_key": int(renewal_row["date_key"]),
                "origination_rate_pct": origination_rate,
                "renewal_rate_pct": renewal_rate,
                "origination_payment": origination_payment,
                "renewal_payment": renewal_payment,
                "shock_pct": shock_pct,
            }
        )
    return pd.DataFrame(rows)


def compute_regional_risk(conn: sqlite3.Connection) -> pd.DataFrame:
    hpi = pd.read_sql(
        """
        select h.region_key, r.region_name, d.full_date, h.index_value
        from fact_housing_price_index h
        join dim_date d using(date_key)
        join dim_region r using(region_key)
        where h.index_type = 'total' and r.region_type = 'province'
        order by r.region_name, d.full_date
        """,
        conn,
        parse_dates=["full_date"],
    )

    origination = pd.read_sql(
        """
        select rate_type, funds_advanced_millions
        from fact_mortgage_originations
        where insurance_type = 'uninsured'
          and date_key = (select max(date_key) from fact_mortgage_originations)
        """,
        conn,
    )
    total_funds = origination["funds_advanced_millions"].sum()
    variable_funds = origination.loc[origination["rate_type"] == "variable", "funds_advanced_millions"].sum()
    national_variable_share_pct = (variable_funds / total_funds * 100) if total_funds else float("nan")

    def nearest(df: pd.DataFrame, target: pd.Timestamp) -> float:
        idx = (df["full_date"] - target).abs().idxmin()
        return df.loc[idx, "index_value"]

    rows = []
    for region_key, group in hpi.groupby("region_key"):
        group = group.sort_values("full_date")
        region_name = group["region_name"].iloc[0]
        jan_2020 = nearest(group, pd.Timestamp("2020-01-01"))
        dec_2022 = nearest(group, pd.Timestamp("2022-12-01"))
        latest_row = group.iloc[-1]
        prior_year = nearest(group, latest_row["full_date"] - pd.DateOffset(years=1))

        price_growth_2020_2022_pct = (dec_2022 - jan_2020) / jan_2020 * 100
        recent_growth_yoy_pct = (latest_row["index_value"] - prior_year) / prior_year * 100

        rows.append(
            {
                "region_key": int(region_key),
                "region_name": region_name,
                "price_growth_2020_2022_pct": price_growth_2020_2022_pct,
                "recent_growth_yoy_pct": recent_growth_yoy_pct,
                "latest_price_index": latest_row["index_value"],
                "variable_share_pct": national_variable_share_pct,
            }
        )

    df = pd.DataFrame(rows)

    def zscore(s: pd.Series) -> pd.Series:
        return (s - s.mean()) / s.std(ddof=0)

    df["risk_score"] = 0.6 * zscore(df["price_growth_2020_2022_pct"]) + 0.4 * zscore(df["recent_growth_yoy_pct"])
    df["risk_rank"] = df["risk_score"].rank(ascending=False, method="first").astype(int)
    return df.sort_values("risk_rank")


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute("DELETE FROM fact_payment_shock")
        conn.execute("DELETE FROM fact_regional_risk_score")

        print("Computing payment shock...")
        shock = compute_payment_shock(conn)
        shock.to_sql("fact_payment_shock", conn, if_exists="append", index=False)
        latest = shock.sort_values("date_key").iloc[-1]
        print(
            f"  latest ({latest['date_key']}): {latest['origination_rate_pct']:.2f}% -> "
            f"{latest['renewal_rate_pct']:.2f}% => payment ${latest['origination_payment']:.0f} -> "
            f"${latest['renewal_payment']:.0f} ({latest['shock_pct']:+.1f}%)"
        )

        print("Computing regional risk score...")
        risk = compute_regional_risk(conn)
        risk[
            ["region_key", "price_growth_2020_2022_pct", "latest_price_index", "variable_share_pct", "risk_score", "risk_rank"]
        ].to_sql("fact_regional_risk_score", conn, if_exists="append", index=False)
        print(risk[["region_name", "price_growth_2020_2022_pct", "recent_growth_yoy_pct", "risk_rank"]].to_string(index=False))

        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    main()
