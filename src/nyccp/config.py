"""Paths, dates and constants shared by every stage."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("NYCCP_DATA", ROOT / "data"))
RAW = DATA / "raw"          # monthly TLC downloads; deleted once aggregated
AGG = DATA / "agg"          # aggregate parquet tables, one file per service-month
REF = DATA / "ref"          # small reference files (zones, CBD boundary, ACS)
DERIVED = DATA / "derived"  # zone classes, zone income, the DuckDB file
RESULTS = ROOT / "results"

TLC_BASE = "https://d37ci6vzurychx.cloudfront.net/trip-data"
ZONE_LOOKUP_URL = "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv"
TAXI_ZONES_URL = "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zones.zip"
# MTA Central Business District geofence, data.ny.gov dataset srxy-5nxn.
CBD_GEOFENCE_URL = "https://data.ny.gov/resource/srxy-5nxn.geojson"

# Congestion pricing began at 12:00 a.m. on Sunday 5 January 2025.
POLICY_START = date(2025, 1, 5)
# Placebo: pretend it began one year earlier, using 2023-2024 data only.
PLACEBO_START = date(2024, 1, 7)  # also a Sunday

FIRST_MONTH = "2023-01"
LAST_MONTH = "2026-10"

# High-volume for-hire vehicles (Uber, Lyft) and yellow taxis.
SERVICES = ("fhvhv", "yellow")
# Per-trip CBD fee charged to riders.
CBD_FEE = {"fhvhv": 1.50, "yellow": 0.75}

# Trip-level sample kept for regressions: 1 in K trips, chosen by hash.
SAMPLE_EVERY = {"fhvhv": 200, "yellow": 40}

# Peak hours used to label trips (pickup hour, weekdays).
PEAK_HOURS = (6, 7, 8, 9, 16, 17, 18, 19)
