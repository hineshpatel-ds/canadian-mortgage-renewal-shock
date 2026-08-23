"""
Generate a short, plain-language stakeholder deck (PowerPoint) summarizing
the mortgage renewal shock analysis, pulling live numbers from the warehouse
so the deck always reflects the latest data.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "warehouse" / "warehouse.db"
OUT_PATH = Path(__file__).resolve().parent / "stakeholder_summary.pptx"

NAVY = RGBColor(0x0F, 0x2A, 0x4A)
ACCENT = RGBColor(0xC0, 0x1E, 0x2E)
GREY = RGBColor(0x44, 0x44, 0x44)


def fetch_numbers() -> dict:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    latest_rate = cur.execute(
        "select rate_pct from fact_rates where series_code='V80691335' "
        "order by date_key desc limit 1"
    ).fetchone()[0]

    shock_date, orig_rate, renew_rate, orig_pay, renew_pay, shock_pct = cur.execute(
        "select d.full_date, s.origination_rate_pct, s.renewal_rate_pct, "
        "s.origination_payment, s.renewal_payment, s.shock_pct "
        "from fact_payment_shock s join dim_date d using(date_key) "
        "order by d.date_key desc limit 1"
    ).fetchone()

    debt_date, debt_ratio = cur.execute(
        "select d.full_date, h.value_pct from fact_household_debt h "
        "join dim_date d using(date_key) "
        "where h.metric='debt_service_ratio' and h.seasonal_adjustment='seasonally_adjusted' "
        "order by d.date_key desc limit 1"
    ).fetchone()

    forecast_date, forecast_val = cur.execute(
        "select d.full_date, f.forecast_pct from fact_debt_service_forecast f "
        "join dim_date d using(date_key) order by d.date_key desc limit 1"
    ).fetchone()

    rate_forecast_date, rate_forecast_val = cur.execute(
        "select d.full_date, f.forecast_pct from fact_rate_forecast f "
        "join dim_date d using(date_key) order by d.date_key desc limit 1"
    ).fetchone()

    top_risk = cur.execute(
        "select r.region_name, s.risk_rank from fact_regional_risk_score s "
        "join dim_region r using(region_key) order by s.risk_rank limit 3"
    ).fetchall()

    origination = cur.execute(
        "select rate_type, funds_advanced_millions from fact_mortgage_originations "
        "where insurance_type='uninsured' "
        "and date_key=(select max(date_key) from fact_mortgage_originations)"
    ).fetchall()
    total_funds = sum(v for _, v in origination if v)
    variable_funds = sum(v for t, v in origination if t == "variable" and v)
    variable_share = variable_funds / total_funds * 100 if total_funds else float("nan")

    conn.close()
    return dict(
        latest_rate=latest_rate,
        shock_date=shock_date, orig_rate=orig_rate, renew_rate=renew_rate,
        orig_pay=orig_pay, renew_pay=renew_pay, shock_pct=shock_pct,
        debt_date=debt_date, debt_ratio=debt_ratio,
        forecast_date=forecast_date, forecast_val=forecast_val,
        rate_forecast_date=rate_forecast_date, rate_forecast_val=rate_forecast_val,
        top_risk=top_risk, variable_share=variable_share,
    )


def add_title_slide(prs: Presentation, subtitle: str) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Canadian Mortgage Renewal Shock"
    slide.shapes.title.text_frame.paragraphs[0].font.color.rgb = NAVY
    slide.shapes.title.text_frame.paragraphs[0].font.size = Pt(40)
    sub = slide.placeholders[1]
    sub.text = subtitle


def add_bullet_slide(prs: Presentation, title: str, bullets: list[str], accent_first: bool = False) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = title
    slide.shapes.title.text_frame.paragraphs[0].font.color.rgb = NAVY
    body = slide.placeholders[1].text_frame
    body.clear()
    for i, text in enumerate(bullets):
        p = body.paragraphs[0] if i == 0 else body.add_paragraph()
        p.text = text
        p.font.size = Pt(20)
        p.font.color.rgb = ACCENT if (accent_first and i == 0) else GREY
        p.space_after = Pt(14)


def build_deck(n: dict) -> None:
    prs = Presentation()

    add_title_slide(
        prs,
        f"What today's rate environment means for households renewing 2020-2022 mortgages\n"
        f"Data as of {n['shock_date']} | Bank of Canada & Statistics Canada",
    )

    add_bullet_slide(
        prs,
        "The problem",
        [
            "During 2020-2022, a wave of Canadian households locked in 5-year fixed mortgages "
            "at the lowest rates in Bank of Canada history.",
            "Those terms are renewing now, in a materially higher-rate environment — "
            f"the posted 5-year conventional mortgage rate is {n['latest_rate']:.2f}% today.",
            "This creates a concentrated wave of payment shock and rising default risk that "
            "banks need to size, forecast, and proactively manage.",
        ],
    )

    add_bullet_slide(
        prs,
        "Key finding: payment shock at renewal",
        [
            f"A representative $400,000 / 25-year mortgage renewing today moves from "
            f"{n['orig_rate']:.2f}% to {n['renew_rate']:.2f}%.",
            f"Monthly payment: ${n['orig_pay']:,.0f} → ${n['renew_pay']:,.0f} "
            f"({n['shock_pct']:+.1f}%).",
            f"National household debt service ratio is {n['debt_ratio']:.2f}% of disposable "
            f"income as of {n['debt_date']}, and is forecast to reach {n['forecast_val']:.2f}% "
            f"by {n['forecast_date']}.",
            f"The 5-year mortgage rate itself is forecast at {n['rate_forecast_val']:.2f}% by "
            f"{n['rate_forecast_date']}, suggesting limited near-term relief.",
        ],
        accent_first=True,
    )

    top_risk_lines = [f"#{rank}: {name}" for name, rank in n["top_risk"]]
    add_bullet_slide(
        prs,
        "Where the risk is concentrated",
        [
            "Provinces ranked by a composite exposure score (2020-2022 housing-price run-up "
            "+ recent price momentum, a proxy for how much larger — and how recently levered — "
            "mortgages in that region are):",
            *[f"  {line}" for line in top_risk_lines],
            f"Nationally, {n['variable_share']:.0f}% of new uninsured mortgage funds advanced "
            "last month were variable-rate — the segment most immediately exposed to further "
            "rate moves.",
        ],
    )

    add_bullet_slide(
        prs,
        "Recommendations",
        [
            "Proactively flag renewal cohorts from the 2020-2022 origination window for "
            "outreach ahead of their renewal date, prioritizing the highest-risk provinces.",
            "Offer amortization-extension or blend-and-extend products to borrowers facing "
            "the largest payment-shock percentages, rather than waiting for delinquency signals.",
            "Track the debt-service-ratio forecast against internal risk-appetite thresholds "
            "quarterly, since it is currently trending toward its post-2008 high.",
            "Monitor variable-rate origination share as a leading indicator of future "
            "renewal-shock concentration.",
        ],
    )

    add_bullet_slide(
        prs,
        "Data & methodology",
        [
            "Bank of Canada Valet API: policy rate, prime rate, posted 5-year conventional "
            "mortgage rate, estimated variable mortgage rate.",
            "Statistics Canada Web Data Service: mortgage lending rates & volumes "
            "(10-10-0006-02), household debt service ratios (11-10-0065-01), mortgage debt "
            "outstanding (10-10-0134-01), new housing price index (18-10-0205-01).",
            "Payment-shock math uses semi-annual compounding, the Canadian mortgage-industry "
            "standard, on a representative $400,000 / 25-year mortgage.",
            "Forecasts are ARIMA(1,1,1) with an 80% confidence interval — short-horizon "
            "directional estimates, not precision targets.",
            "All figures are real, live public data — no simulated inputs.",
        ],
    )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    prs.save(OUT_PATH)
    print(f"Saved {OUT_PATH}")


def main() -> None:
    numbers = fetch_numbers()
    build_deck(numbers)


if __name__ == "__main__":
    main()
