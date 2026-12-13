"""Download TLC trip files and expose each as one cleaned, standardised trip table.

Yellow taxis and high-volume for-hire vehicles (Uber, Lyft) publish different
columns; ``trips_sql`` maps both onto the same names so every later query can
treat them alike.
"""
from __future__ import annotations

import time
from pathlib import Path

import requests

from . import config


def months(first: str = config.FIRST_MONTH, last: str = config.LAST_MONTH) -> list[str]:
    """Inclusive list of 'YYYY-MM' strings."""
    y, m = map(int, first.split("-"))
    last_y, last_m = map(int, last.split("-"))
    out = []
    while (y, m) <= (last_y, last_m):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def next_month(month: str) -> str:
    y, m = map(int, month.split("-"))
    return f"{y + 1:04d}-01" if m == 12 else f"{y:04d}-{m + 1:02d}"


def trip_url(service: str, month: str) -> str:
    return f"{config.TLC_BASE}/{service}_tripdata_{month}.parquet"


def download(service: str, month: str, dest_dir: Path = config.RAW, retries: int = 6,
             pause: float = 3.0, max_seconds: float = 180) -> Path:
    """Stream one monthly file to disk; skip if it is already there.

    The TLC server refuses requests (HTTP 403) for a while after heavy use, so a
    refusal waits 5, 10, 20... minutes before trying again, and every download
    is followed by a short pause.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / f"{service}_{month}.parquet"
    if path.exists() and path.stat().st_size > 0:
        return path
    part = path.with_suffix(".part")
    for attempt in range(retries):
        try:
            started = time.time()
            with requests.get(trip_url(service, month), stream=True, timeout=120) as r:
                r.raise_for_status()
                with open(part, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1 << 20):
                        f.write(chunk)
                        if time.time() - started > max_seconds:  # a trickling connection never times out
                            raise requests.ConnectionError(f"download took over {max_seconds}s")
            part.rename(path)
            time.sleep(pause)
            return path
        except requests.RequestException as e:
            if attempt == retries - 1:
                raise
            refused = getattr(getattr(e, "response", None), "status_code", None) in (403, 429)
            wait = 300 * 2**attempt if refused else 10 * (attempt + 1)
            print(f"  {service} {month}: {e.__class__.__name__}; retrying in {wait // 60} min", flush=True)
            time.sleep(wait)
    return path


def file_columns(con, path: Path | str) -> dict[str, str]:
    """Lower-cased column name -> actual name (TLC changes capitalisation across years)."""
    cols = con.sql(f"SELECT * FROM read_parquet('{path}') LIMIT 0").columns
    return {c.lower(): c for c in cols}


def _col(cols: dict[str, str], name: str, default: str = "0") -> str:
    real = cols.get(name.lower())
    return f'"{real}"' if real else default


def trips_sql(service: str, path: Path | str, month: str, cols: dict[str, str]) -> str:
    """SELECT returning cleaned trips with standard column names.

    Filters (same for both services): pickup inside the file's month, a known
    zone at both ends (1-263), 1 minute to 4 hours, 0-100 miles, average speed
    0.5-80 mph, non-negative fares. Yellow also drops no-charge, disputed and
    voided payments, and keeps only metered trips (RatecodeID 1): from 2024 a
    fast-growing share of yellow records, mostly outer-borough trips, carry no
    rate code (app-booked, priced up front), and that shift has nothing to do
    with congestion pricing.
    """
    start, end = f"{month}-01", f"{next_month(month)}-01"
    cbd = _col(cols, "cbd_congestion_fee")
    if service == "fhvhv":
        airport = _col(cols, "airport_fee")
        return f"""
        SELECT
            'fhvhv' AS service,
            CASE hvfhs_license_num WHEN 'HV0003' THEN 'uber'
                                   WHEN 'HV0005' THEN 'lyft' ELSE 'other' END AS company,
            pickup_datetime AS pickup_ts,
            PULocationID AS pu_zone,
            DOLocationID AS do_zone,
            trip_miles::DOUBLE AS miles,
            trip_time::DOUBLE AS secs,
            base_passenger_fare::DOUBLE AS fare,
            (base_passenger_fare + tolls + bcf + sales_tax + congestion_surcharge
             + coalesce({airport}, 0) + coalesce({cbd}, 0))::DOUBLE AS rider_total,
            driver_pay::DOUBLE AS driver_pay,
            coalesce({cbd}, 0)::DOUBLE AS cbd_fee,
            tips::DOUBLE AS tips,
            epoch(pickup_datetime - request_datetime)::DOUBLE AS wait_secs,
            TRUE AS standard_rate
        FROM read_parquet('{path}')
        WHERE pickup_datetime >= TIMESTAMP '{start}' AND pickup_datetime < TIMESTAMP '{end}'
          AND PULocationID BETWEEN 1 AND 263 AND DOLocationID BETWEEN 1 AND 263
          AND trip_time BETWEEN 60 AND 14400
          AND trip_miles > 0 AND trip_miles < 100
          AND trip_miles / (trip_time / 3600.0) BETWEEN 0.5 AND 80
          AND base_passenger_fare >= 0 AND driver_pay >= 0
        """
    if service == "yellow":
        secs = "epoch(tpep_dropoff_datetime - tpep_pickup_datetime)"
        return f"""
        SELECT
            'yellow' AS service,
            'yellow' AS company,
            tpep_pickup_datetime AS pickup_ts,
            PULocationID AS pu_zone,
            DOLocationID AS do_zone,
            trip_distance::DOUBLE AS miles,
            {secs}::DOUBLE AS secs,
            fare_amount::DOUBLE AS fare,
            (total_amount - tip_amount)::DOUBLE AS rider_total,
            NULL::DOUBLE AS driver_pay,
            coalesce({cbd}, 0)::DOUBLE AS cbd_fee,
            tip_amount::DOUBLE AS tips,
            NULL::DOUBLE AS wait_secs,
            coalesce(RatecodeID = 1, FALSE) AS standard_rate
        FROM read_parquet('{path}')
        WHERE tpep_pickup_datetime >= TIMESTAMP '{start}' AND tpep_pickup_datetime < TIMESTAMP '{end}'
          AND PULocationID BETWEEN 1 AND 263 AND DOLocationID BETWEEN 1 AND 263
          AND {secs} BETWEEN 60 AND 14400
          AND trip_distance > 0 AND trip_distance < 100
          AND trip_distance / ({secs} / 3600.0) BETWEEN 0.5 AND 80
          AND fare_amount > 0 AND total_amount > 0
          AND coalesce(payment_type, 0) NOT IN (3, 4, 6)
          AND RatecodeID = 1
        """
    raise ValueError(f"unknown service {service!r}")


def raw_count_sql(service: str, path: Path | str, month: str) -> str:
    ts = "pickup_datetime" if service == "fhvhv" else "tpep_pickup_datetime"
    start, end = f"{month}-01", f"{next_month(month)}-01"
    return (
        f"SELECT count(*) FROM read_parquet('{path}') "
        f"WHERE {ts} >= TIMESTAMP '{start}' AND {ts} < TIMESTAMP '{end}'"
    )
