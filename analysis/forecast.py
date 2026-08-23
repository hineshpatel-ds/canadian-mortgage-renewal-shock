"""
Short-horizon forecasts (ARIMA) for:
  - the 5-year conventional mortgage rate (12 months ahead)
  - the national household debt service ratio (4 quarters ahead)

Written to fact_rate_forecast / fact_debt_service_forecast. Forecast dates
that don't already exist in dim_date are added first so the new fact rows
have a valid date_key to join against.
"""
from __future__ import annotations

import sqlite3
import warnings
from pathlib import Path

import pandas as pd
from statsmodels.tsa.arima.model import ARIMA

DB_PATH = Path(__file__).resolve().parent.parent / "warehouse" / "warehouse.db"

warnings.filterwarnings("ignore")


def date_key(ts: pd.Timestamp) -> int:
    return ts.year * 10000 + ts.month * 100 + 1


def ensure_dim_date(conn: sqlite3.Connection, dates: list[pd.Timestamp]) -> None:
    existing = {row[0] for row in conn.execute("select date_key from dim_date")}
    new_rows = []
    for ts in dates:
        dk = date_key(ts)
        if dk in existing:
            continue
        existing.add(dk)
        new_rows.append((dk, ts.strftime("%Y-%m-%d"), ts.year, ts.quarter, ts.month))
    if new_rows:
        conn.executemany(
            "insert into dim_date (date_key, full_date, year, quarter, month) values (?,?,?,?,?)",
            new_rows,
        )


def forecast_series(series: pd.Series, steps: int, freq: str) -> pd.DataFrame:
    model = ARIMA(series, order=(1, 1, 1))
    fit = model.fit()
    result = fit.get_forecast(steps=steps)
    frame = result.summary_frame(alpha=0.2)  # 80% interval
    future_index = pd.date_range(series.index[-1], periods=steps + 1, freq=freq)[1:]
    frame.index = future_index
    return frame


def forecast_mortgage_rate(conn: sqlite3.Connection) -> None:
    df = pd.read_sql(
        """
        select d.full_date, r.rate_pct from fact_rates r
        join dim_date d using(date_key)
        where r.series_code = 'V80691335'
        order by d.full_date
        """,
        conn,
        parse_dates=["full_date"],
    ).set_index("full_date")
    series = df["rate_pct"].asfreq("MS").ffill()

    frame = forecast_series(series, steps=12, freq="MS")
    ensure_dim_date(conn, list(frame.index))

    rows = [
        {
            "date_key": date_key(ts),
            "series_label": "Conventional mortgage rate, 5-year (forecast)",
            "forecast_pct": row["mean"],
            "lower_pct": row["mean_ci_lower"],
            "upper_pct": row["mean_ci_upper"],
        }
        for ts, row in frame.iterrows()
    ]
    pd.DataFrame(rows).to_sql("fact_rate_forecast", conn, if_exists="append", index=False)
    print(f"  mortgage rate forecast: {frame.iloc[-1]['mean']:.2f}% by {frame.index[-1].date()} "
          f"(80% CI {frame.iloc[-1]['mean_ci_lower']:.2f}-{frame.iloc[-1]['mean_ci_upper']:.2f})")


def forecast_debt_service_ratio(conn: sqlite3.Connection) -> None:
    df = pd.read_sql(
        """
        select d.full_date, h.value_pct from fact_household_debt h
        join dim_date d using(date_key)
        where h.metric = 'debt_service_ratio' and h.seasonal_adjustment = 'seasonally_adjusted'
        order by d.full_date
        """,
        conn,
        parse_dates=["full_date"],
    ).set_index("full_date")
    series = df["value_pct"].asfreq("QS").ffill()

    frame = forecast_series(series, steps=4, freq="QS")
    ensure_dim_date(conn, list(frame.index))

    rows = [
        {
            "date_key": date_key(ts),
            "metric": "debt_service_ratio",
            "forecast_pct": row["mean"],
            "lower_pct": row["mean_ci_lower"],
            "upper_pct": row["mean_ci_upper"],
        }
        for ts, row in frame.iterrows()
    ]
    pd.DataFrame(rows).to_sql("fact_debt_service_forecast", conn, if_exists="append", index=False)
    print(f"  debt service ratio forecast: {frame.iloc[-1]['mean']:.2f}% by {frame.index[-1].date()} "
          f"(80% CI {frame.iloc[-1]['mean_ci_lower']:.2f}-{frame.iloc[-1]['mean_ci_upper']:.2f})")


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute("DELETE FROM fact_rate_forecast")
        conn.execute("DELETE FROM fact_debt_service_forecast")

        print("Forecasting 5-year conventional mortgage rate...")
        forecast_mortgage_rate(conn)

        print("Forecasting household debt service ratio...")
        forecast_debt_service_ratio(conn)

        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    main()
