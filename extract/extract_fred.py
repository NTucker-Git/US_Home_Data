import argparse
import csv
import json
import os
import sys
import time
from datetime import date
from pathlib import Path

import requests
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")
API_KEY = os.getenv("FRED_API_KEY")
if not API_KEY:
    raise SystemExit("FRED_API_KEY not found. Check your .env file.")

URL = "https://api.stlouisfed.org/fred/series/observations"

# Series IDs verified against the FRED API on 2026-11-01 (see docs/report_spec.md)
SERIES_IDS = [
    # Mortgage rates: Freddie Mac weekly averages
    "MORTGAGE30US",   # 30-year fixed
    "MORTGAGE15US",   # 15-year fixed
    # Mortgage rates: Optimal Blue daily indexes by loan type (from 2017)
    "OBMMIC30YF",     # 30-year fixed conforming
    "OBMMIC15YF",     # 15-year fixed conforming
    "OBMMIFHA30YF",   # 30-year fixed FHA
    "OBMMIVA30YF",    # 30-year fixed VA
    "OBMMIUSDA30YF",  # 30-year fixed USDA
    "OBMMIJUMBO30YF", # 30-year fixed jumbo
    "DGS10",          # 10-year Treasury yield (daily), for the mortgage rate spread
    # Home prices and sales
    "CSUSHPISA",      # S&P Cotality Case-Shiller U.S. National Home Price Index
    "USSTHPI",        # FHFA all-transactions house price index
    "MSPUS",          # median sales price of new houses sold
    "ASPUS",          # average sales price of new houses sold
    "HSN1F",          # new one-family houses sold
    "MSACSR",         # monthly supply of new houses
    "EXHOSLUSM495S",  # existing home sales (FRED keeps only the latest ~13 months)
    # Listings: Realtor.com housing inventory (from 2016)
    "MEDLISPRIUS",    # median listing price
    "MEDLISPRIPERSQUFEEUS",  # median listing price per square foot
    "MEDSQUFEEUS",    # median home size in square feet
    "ACTLISCOUUS",    # active listing count
    "NEWLISCOUUS",    # new listing count
    "PENLISCOUUS",    # pending listing count
    "PRIREDCOUUS",    # price reduced count
    "MEDDAYONMARUS",  # median days on market
    # New supply: the construction pipeline
    "PERMIT",         # building permits, total
    "PERMIT1",        # building permits, single-family
    "AUTHNOTTSA",     # permitted but not yet started
    "HOUST",          # housing starts, total
    "HOUST1F",        # housing starts, single-family
    "UNDCONTSA",      # under construction
    "COMPUTSA",       # completed
    # Rentals, ownership, and vacancy
    "CUSR0000SEHA",   # CPI rent of primary residence
    "CUSR0000SAH1",   # CPI shelter
    "CUSR0000SEHC",   # CPI owners' equivalent rent
    "RRVRUSQ156N",    # rental vacancy rate
    "RHVRUSQ156N",    # homeowner vacancy rate
    "EVACANTUSQ176N", # vacant housing units
    "RSAHORUSQ156S",  # homeownership rate
    # Affordability, credit risk, and the economy
    "MEHOINUSA672N",  # real median household income (annual)
    "MEHOINUSA646N",  # median household income, current dollars (annual; added 2026-11-17)
    "MDSP",           # mortgage debt service payments as % of disposable income
    "DRSFRMACBS",     # single-family mortgage delinquency rate
    "UNRATE",         # unemployment rate
    "POPTHM",         # population
]

# State-level series: one ID per metric per state, built from a pattern where
# {st} is the two-letter state code. All 51 x 13 IDs verified on 2026-11-28.
# Realtor.com has no "DC" series; DC's data is published under its county FIPS
# code 11001 (DC is a single county, so it covers the same area).
REALTOR_DC_CODE = "11001"
REALTOR_STATE_PATTERNS = [
    # Realtor.com housing inventory (monthly, from 2016-07)
    "MEDLISPRI{st}",           # median listing price
    "MEDLISPRIPERSQUFEE{st}",  # median listing price per square foot
    "MEDSQUFEE{st}",           # median home size in square feet
    "ACTLISCOU{st}",           # active listing count
    "NEWLISCOU{st}",           # new listing count
    "PENLISCOU{st}",           # pending listing count
    "PRIREDCOU{st}",           # price reduced count
    "MEDDAYONMAR{st}",         # median days on market
]
OTHER_STATE_PATTERNS = [
    "{st}STHPI",               # FHFA all-transactions house price index (quarterly)
    "{st}UR",                  # unemployment rate (monthly)
    "MEHOINUS{st}A672N",       # real median household income (annual)
    "MEHOINUS{st}A646N",       # median household income, current dollars (annual)
    "{st}POP",                 # resident population (annual)
]
STATES_SEED = PROJECT_ROOT / "us_home_dbt" / "seeds" / "states.csv"

# FRED allows 120 requests per minute; 0.55 s between requests stays under that.
REQUEST_PAUSE_SECONDS = 0.55


def state_series_ids():
    """Build the state series IDs from the patterns and the dbt states seed."""
    with open(STATES_SEED, newline="", encoding="utf-8") as f:
        state_codes = [row["state_code"] for row in csv.DictReader(f)]
    ids = []
    for st in state_codes:
        realtor_code = REALTOR_DC_CODE if st == "DC" else st
        ids += [p.format(st=realtor_code) for p in REALTOR_STATE_PATTERNS]
        ids += [p.format(st=st) for p in OTHER_STATE_PATTERNS]
    return ids


parser = argparse.ArgumentParser(description="Download FRED series as raw JSON.")
parser.add_argument(
    "--scope",
    choices=["national", "state", "all"],
    default="all",
    help="national = the SERIES_IDS list, state = 51 states x 13 metrics, all = both (default)",
)
args = parser.parse_args()

series_to_fetch = []
if args.scope in ("national", "all"):
    series_to_fetch += SERIES_IDS
if args.scope in ("state", "all"):
    series_to_fetch += state_series_ids()
print(f"Scope '{args.scope}': {len(series_to_fetch)} series")

out_dir = PROJECT_ROOT / "raw" / "fred"
out_dir.mkdir(parents=True, exist_ok=True)

failed = []
for i, series_id in enumerate(series_to_fetch):
    if i > 0:
        time.sleep(REQUEST_PAUSE_SECONDS)  # stay under FRED's rate limit
    try:
        response = requests.get(
            URL,
            params={"series_id": series_id, "api_key": API_KEY, "file_type": "json"},
            timeout=30,
        )
        response.raise_for_status()  # stops loudly on HTTP errors
        data = response.json()
    except requests.RequestException as e:
        # Keep going so one bad series doesn't block the rest, but remember it.
        # Error messages include the request URL, so hide the API key before printing.
        print(f"FAILED {series_id}: {str(e).replace(API_KEY, '***')}")
        failed.append(series_id)
        continue

    out_file = out_dir / f"{series_id}_{date.today()}.json"
    out_file.write_text(json.dumps(data), encoding="utf-8")
    print(f"Saved {len(data['observations']):>6} observations to {out_file.name}")

if failed:
    # A non-zero exit tells the pipeline wrapper not to run the later steps
    sys.exit(f"{len(failed)} of {len(series_to_fetch)} series failed: {', '.join(failed)}")

print(f"All {len(series_to_fetch)} series saved.")
