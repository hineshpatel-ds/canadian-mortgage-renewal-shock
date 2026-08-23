"""
Pull household-debt and mortgage-related tables from the Statistics Canada
Web Data Service (WDS) API (https://www.statcan.gc.ca/en/developers/wds)
and cache the raw full-table CSVs to data/raw/.

Table IDs were confirmed live against getCubeMetadata before being hardcoded
here (StatCan's "10-10-0006-02" style table numbers map to an 8-digit
productId by dropping the dashes and the trailing revision suffix).
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import requests

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

WDS_BASE = "https://www150.statcan.gc.ca/t1/wds/rest"

# productId -> (label, table number for reference)
TABLES = {
    10100006: ("mortgage_lending_rates", "10-10-0006-02"),   # funds advanced & rates, by mortgage type, monthly since 2013
    11100065: ("household_debt_service", "11-10-0065-01"),    # household debt service ratio, quarterly since 1990
    10100134: ("mortgage_loans_outstanding", "10-10-0134-01"), # chartered bank mortgage loans outstanding, quarterly since 1982
    18100205: ("new_housing_price_index", "18-10-0205-01"),    # new housing price index by region, monthly since 1981
}


def fetch_table_csv(product_id: int) -> bytes:
    resp = requests.get(f"{WDS_BASE}/getFullTableDownloadCSV/{product_id}/en", timeout=30)
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("status") != "SUCCESS":
        raise RuntimeError(f"WDS error for {product_id}: {payload}")
    zip_url = payload["object"]

    zip_resp = requests.get(zip_url, timeout=120)
    zip_resp.raise_for_status()
    return zip_resp.content


def main() -> None:
    for product_id, (label, table_number) in TABLES.items():
        print(f"Fetching StatCan table {table_number} ({label}) ...")
        zip_bytes = fetch_table_csv(product_id)
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv") and "MetaData" not in n]
            if not csv_names:
                raise RuntimeError(f"No data CSV found in zip for {product_id}: {zf.namelist()}")
            csv_name = csv_names[0]
            data = zf.read(csv_name)

        out_path = RAW_DIR / f"statcan_{label}.csv"
        out_path.write_bytes(data)
        print(f"  -> saved {out_path.name} ({len(data) / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
