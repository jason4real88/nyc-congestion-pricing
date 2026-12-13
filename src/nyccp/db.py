"""One DuckDB file with documented views over the aggregate tables.

Both the analysis code and the plain-English question assistant query this
file, so the view and column comments below double as the assistant's schema.
"""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from . import config

DB_PATH = config.DERIVED / "nyccp.duckdb"

METRIC_DOC = {
    "trips": "number of trips",
    "miles": "total trip miles",
    "secs": "total trip duration in seconds (pickup to dropoff)",
    "fare": "total base fare in USD before fees and tips (yellow: metered fare; Uber/Lyft: base passenger fare)",
    "rider_total": "total paid by riders in USD excluding tips: fare plus tolls, taxes, surcharges and the CBD fee",
    "driver_pay": "total paid to drivers in USD excluding tips (Uber/Lyft only; NULL for yellow taxis)",
    "cbd_fee": "total congestion pricing CBD fee charged to riders in USD (0 before 2025-01-05)",
    "tips": "total tips in USD (yellow: card tips only)",
    "trips_charged": "number of trips that paid the CBD fee",
    "wait_secs": "total seconds from ride request to pickup (Uber/Lyft only)",
    "trips_with_wait": "number of trips with a known wait time",
}

VIEWS = {
    "zones": (
        "SELECT * FROM zone_table",
        "One row per TLC taxi zone (1-263) with its congestion-zone class and ACS 2020-2024 neighbourhood data.",
        {
            "zone": "taxi zone id; joins to pu_zone / do_zone",
            "borough": "Manhattan, Brooklyn, Queens, Bronx, Staten Island, or EWR",
            "zone_name": "zone name, e.g. 'Midtown Center'",
            "class": "'cbd' = inside the congestion relief zone (Manhattan south of 60th St), "
                     "'boundary' = cut by the boundary, 'outside' = outside it",
            "population": "residents (ACS 2020-2024)",
            "households": "households (ACS 2020-2024)",
            "median_income": "population-weighted median household income of the zone's census tracts, USD",
            "income_quintile": "1 (poorest fifth of residents outside the CBD) to 5 (richest fifth); "
                               "NULL for CBD and boundary zones, airports, parks and other zones with "
                               "under 1,500 residents",
            "share_no_vehicle": "share of households with no car",
        },
    ),
    "zone_day": (
        f"SELECT * FROM read_parquet('{config.AGG}/zone_day/*.parquet')",
        "Trips per day by pickup zone and the class of the dropoff zone.",
        {"service": "'yellow' (yellow taxi) or 'fhvhv' (Uber and Lyft)", "date": "pickup date",
         "pu_zone": "pickup taxi zone", "do_class": "class of the dropoff zone: cbd / boundary / outside",
         **METRIC_DOC},
    ),
    "zone_day_do": (
        f"SELECT * FROM read_parquet('{config.AGG}/zone_day_do/*.parquet')",
        "Trips per day by dropoff zone and the class of the pickup zone.",
        {"service": "'yellow' or 'fhvhv'", "date": "pickup date", "do_zone": "dropoff taxi zone",
         "pu_class": "class of the pickup zone: cbd / boundary / outside", **METRIC_DOC},
    ),
    "class_hour": (
        f"SELECT * FROM read_parquet('{config.AGG}/class_hour/*.parquet')",
        "Trips per pickup hour by company and the classes of the pickup and dropoff zones.",
        {"service": "'yellow' or 'fhvhv'", "company": "'uber', 'lyft' or 'yellow'", "date": "pickup date",
         "hour": "pickup hour 0-23", "pu_class": "class of pickup zone", "do_class": "class of dropoff zone",
         **METRIC_DOC},
    ),
    "od_month": (
        f"SELECT * FROM read_parquet('{config.AGG}/od_month/*.parquet')",
        "Trips per month between each pair of zones, split into weekday peak (pickup hour 6, 7, 8, 9, "
        "16, 17, 18 or 19, i.e. 6:00-9:59am and 4:00-7:59pm), "
        "weekday off-peak and weekend.",
        {"service": "'yellow' or 'fhvhv'", "month": "'YYYY-MM'",
         "period": "'weekday_peak', 'weekday_offpeak' or 'weekend'",
         "pu_zone": "pickup taxi zone", "do_zone": "dropoff taxi zone", **METRIC_DOC},
    ),
}


def _comment(s: str) -> str:
    return s.replace("'", "''")


def zone_table() -> pd.DataFrame:
    classes = pd.read_csv(config.DERIVED / "zone_class.csv")[["zone", "borough", "zone_name", "class"]]
    income = pd.read_csv(config.DERIVED / "zone_income.csv")[
        ["zone", "population", "households", "median_income", "income_quintile", "share_no_vehicle"]
    ]
    z = classes.merge(income, on="zone", how="left")
    z["income_quintile"] = z["income_quintile"].astype("Int64")
    return z


def build(path: Path = DB_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    con = duckdb.connect(str(path))
    con.register("zone_df", zone_table())
    con.sql("CREATE TABLE zone_table AS SELECT * FROM zone_df")
    for name, (sql, doc, cols) in VIEWS.items():
        con.sql(f"CREATE VIEW {name} AS {sql}")
        con.sql(f"COMMENT ON VIEW {name} IS '{_comment(doc)}'")
        for col, cdoc in cols.items():
            con.sql(f"COMMENT ON COLUMN {name}.{col} IS '{_comment(cdoc)}'")
    con.close()
    return path


def connect(read_only: bool = True) -> duckdb.DuckDBPyConnection:
    return duckdb.connect(str(DB_PATH), read_only=read_only)


def schema_text(con) -> str:
    """Plain-text schema with comments, for the question assistant's prompt."""
    lines = []
    for name, (_, doc, cols) in VIEWS.items():
        lines.append(f"VIEW {name}: {doc}")
        types = dict(con.execute(f"SELECT column_name, column_type FROM (DESCRIBE {name})").fetchall())
        for col, t in types.items():
            lines.append(f"  {col} {t}" + (f" -- {cols[col]}" if col in cols else ""))
        lines.append("")
    return "\n".join(lines)
