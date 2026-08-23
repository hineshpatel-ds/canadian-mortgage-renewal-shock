"""
Pull mortgage/policy interest rate series from the Bank of Canada Valet API
(https://www.bankofcanada.ca/valet/docs) and cache raw JSON to data/raw/.

Series were resolved by searching the live Valet series list
(data/raw/boc_series_list.json) for mortgage-related terms, then confirmed
to have recent observations before being hardcoded here.
"""
from __future__ import annotations

import json
from pathlib import Path

import requests

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

BASE_URL = "https://www.bankofcanada.ca/valet/observations/{series}/json"

# series_code -> human label
SERIES = {
    "V39079": "policy_rate",                  # Target for the overnight rate
    "V80691311": "prime_rate",                 # Chartered bank prime rate
    "V80691335": "conventional_mortgage_5yr",   # Conventional mortgage: 5-year
    "BROKER_AVERAGE_5YR_VRM": "variable_mortgage_5yr_est",  # Estimated variable mortgage rate
}

START_DATE = "2010-01-01"


def fetch_series(series_code: str) -> dict:
    url = BASE_URL.format(series=series_code)
    resp = requests.get(url, params={"start_date": START_DATE}, timeout=30)
    resp.raise_for_status()
    return resp.json()


def main() -> None:
    for series_code, label in SERIES.items():
        print(f"Fetching {series_code} ({label}) ...")
        data = fetch_series(series_code)
        obs = data.get("observations", [])
        out_path = RAW_DIR / f"boc_{label}.json"
        out_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        print(f"  -> {len(obs)} observations saved to {out_path.name}")


if __name__ == "__main__":
    main()
