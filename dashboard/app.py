"""
Streamlit dashboard for the Canadian Mortgage Renewal Shock analysis.
Run with: streamlit run dashboard/app.py
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

DB_PATH = Path(__file__).resolve().parent.parent / "warehouse" / "warehouse.db"

st.set_page_config(page_title="Canadian Mortgage Renewal Shock", layout="wide")


@st.cache_data
def load_data():
    conn = sqlite3.connect(DB_PATH)
    rates = pd.read_sql(
        "select d.full_date, r.series_label, r.rate_pct from fact_rates r "
        "join dim_date d using(date_key) order by d.full_date",
        conn, parse_dates=["full_date"],
    )
    rate_forecast = pd.read_sql(
        "select d.full_date, f.series_label, f.forecast_pct, f.lower_pct, f.upper_pct "
        "from fact_rate_forecast f join dim_date d using(date_key) order by d.full_date",
        conn, parse_dates=["full_date"],
    )
    shock = pd.read_sql(
        "select d.full_date, s.origination_rate_pct, s.renewal_rate_pct, "
        "s.origination_payment, s.renewal_payment, s.shock_pct "
        "from fact_payment_shock s join dim_date d using(date_key) order by d.full_date",
        conn, parse_dates=["full_date"],
    )
    debt = pd.read_sql(
        "select d.full_date, h.metric, h.seasonal_adjustment, h.value_pct "
        "from fact_household_debt h join dim_date d using(date_key) "
        "where h.seasonal_adjustment='seasonally_adjusted' order by d.full_date",
        conn, parse_dates=["full_date"],
    )
    debt_forecast = pd.read_sql(
        "select d.full_date, f.metric, f.forecast_pct, f.lower_pct, f.upper_pct "
        "from fact_debt_service_forecast f join dim_date d using(date_key) order by d.full_date",
        conn, parse_dates=["full_date"],
    )
    risk = pd.read_sql(
        "select r.region_name, s.price_growth_2020_2022_pct, s.latest_price_index, "
        "s.variable_share_pct, s.risk_score, s.risk_rank "
        "from fact_regional_risk_score s join dim_region r using(region_key) "
        "order by s.risk_rank",
        conn,
    )
    originations = pd.read_sql(
        "select d.full_date, o.insurance_type, o.rate_type, o.funds_advanced_millions "
        "from fact_mortgage_originations o join dim_date d using(date_key) "
        "where o.insurance_type='uninsured' order by d.full_date",
        conn, parse_dates=["full_date"],
    )
    conn.close()
    return rates, rate_forecast, shock, debt, debt_forecast, risk, originations


rates, rate_forecast, shock, debt, debt_forecast, risk, originations = load_data()

st.title("Canadian Mortgage Renewal Shock & Household Debt Risk")
st.caption(
    "Real, live data from the Bank of Canada Valet API and Statistics Canada Web Data Service — "
    "no simulated data. Built to analyze the risk that households who locked in ultra-low mortgage "
    "rates in 2020-2022 face as those terms renew at today's much higher rates."
)

latest_shock = shock.sort_values("full_date").iloc[-1]
latest_rate = rates[rates["series_label"] == "Conventional mortgage rate, 5-year"].sort_values("full_date").iloc[-1]
latest_debt = debt[debt["metric"] == "debt_service_ratio"].sort_values("full_date").iloc[-1]

col1, col2, col3, col4 = st.columns(4)
col1.metric("Current 5-yr posted mortgage rate", f"{latest_rate['rate_pct']:.2f}%")
col2.metric(
    "Payment shock vs. 5 years ago",
    f"{latest_shock['shock_pct']:+.1f}%",
    help="Monthly payment change on a representative $400,000 / 25-year mortgage renewing today "
         "vs. the rate available when it was originated 5 years ago.",
)
col3.metric("Monthly payment (then → now)", f"${latest_shock['origination_payment']:,.0f} → ${latest_shock['renewal_payment']:,.0f}")
col4.metric("Household debt service ratio", f"{latest_debt['value_pct']:.2f}%")

st.divider()

left, right = st.columns([3, 2])

with left:
    st.subheader("Mortgage & policy rates over time, with 12-month forecast")
    fig = go.Figure()
    for label, group in rates.groupby("series_label"):
        fig.add_trace(go.Scatter(x=group["full_date"], y=group["rate_pct"], mode="lines", name=label))
    if not rate_forecast.empty:
        fc = rate_forecast.sort_values("full_date")
        fig.add_trace(go.Scatter(x=fc["full_date"], y=fc["forecast_pct"], mode="lines",
                                  name="5-yr mortgage rate (forecast)", line=dict(dash="dash")))
        fig.add_trace(go.Scatter(
            x=pd.concat([fc["full_date"], fc["full_date"][::-1]]),
            y=pd.concat([fc["upper_pct"], fc["lower_pct"][::-1]]),
            fill="toself", fillcolor="rgba(99,110,250,0.15)", line=dict(width=0),
            name="80% forecast interval", showlegend=True,
        ))
    fig.update_layout(yaxis_title="Rate (%)", xaxis_title=None, legend=dict(orientation="h", y=-0.2), height=430)
    st.plotly_chart(fig, use_container_width=True)

with right:
    st.subheader("Provincial renewal-risk ranking")
    st.caption("Composite score from 2020-2022 new-housing price run-up + recent price momentum "
               "(a proxy for how much larger, and how recently levered, mortgages in that region are).")
    fig2 = px.bar(
        risk.sort_values("risk_score"), x="risk_score", y="region_name", orientation="h",
        color="risk_score", color_continuous_scale="RdYlGn_r",
        labels={"risk_score": "Risk score (z)", "region_name": ""},
    )
    fig2.update_layout(height=430, coloraxis_showscale=False)
    st.plotly_chart(fig2, use_container_width=True)

st.divider()

left2, right2 = st.columns([3, 2])

with left2:
    st.subheader("Payment shock by renewal vintage")
    fig3 = px.line(shock, x="full_date", y="shock_pct", labels={"full_date": "", "shock_pct": "Payment shock (%)"})
    fig3.add_hline(y=0, line_dash="dot", line_color="gray")
    fig3.update_layout(height=380)
    st.plotly_chart(fig3, use_container_width=True)
    st.caption("Positive = households renewing that month pay more per month than they did on origination; "
               "negative = they pay less (as in 2020-2021, when rates kept falling).")

with right2:
    st.subheader("Household debt service ratio, with forecast")
    fig4 = go.Figure()
    dsr = debt[debt["metric"] == "debt_service_ratio"]
    fig4.add_trace(go.Scatter(x=dsr["full_date"], y=dsr["value_pct"], mode="lines", name="Actual"))
    if not debt_forecast.empty:
        dfc = debt_forecast.sort_values("full_date")
        fig4.add_trace(go.Scatter(x=dfc["full_date"], y=dfc["forecast_pct"], mode="lines",
                                   name="Forecast", line=dict(dash="dash")))
        fig4.add_trace(go.Scatter(
            x=pd.concat([dfc["full_date"], dfc["full_date"][::-1]]),
            y=pd.concat([dfc["upper_pct"], dfc["lower_pct"][::-1]]),
            fill="toself", fillcolor="rgba(99,110,250,0.15)", line=dict(width=0), name="80% interval",
        ))
    fig4.update_layout(yaxis_title="% of disposable income", height=380, legend=dict(orientation="h", y=-0.3))
    st.plotly_chart(fig4, use_container_width=True)

st.divider()
st.subheader("New mortgage originations by rate type (uninsured, national)")
fig5 = px.area(
    originations, x="full_date", y="funds_advanced_millions", color="rate_type",
    labels={"full_date": "", "funds_advanced_millions": "Funds advanced ($M)", "rate_type": "Rate type"},
)
fig5.update_layout(height=380)
st.plotly_chart(fig5, use_container_width=True)
st.caption(
    "Source: Bank of Canada Valet API (policy rate, prime rate, posted & estimated mortgage rates) and "
    "Statistics Canada Web Data Service (tables 10-10-0006-02, 11-10-0065-01, 10-10-0134-01, 18-10-0205-01). "
    "Payment-shock figures use a representative $400,000, 25-year-amortization mortgage with semi-annual "
    "compounding, the Canadian mortgage-industry standard."
)
