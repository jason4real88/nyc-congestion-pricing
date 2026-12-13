"""Turn one month of raw trips into small aggregate tables, then delete the raw file.

Raw TLC files for 2023-2026 come to ~25 GB; the aggregates below are ~1 GB.
Every table carries the same additive metrics, so any coarser view
(per week, per borough, per zone class) is a GROUP BY away.
"""
from __future__ import annotations

import time
from pathlib import Path

import duckdb
import pandas as pd

from . import config, tlc

def metrics(scale: int = 1) -> str:
    k = f" * {scale}" if scale != 1 else ""
    return f"""
    count(*){k} AS trips,
    sum(miles){k} AS miles,
    sum(secs){k} AS secs,
    sum(fare){k} AS fare,
    sum(rider_total){k} AS rider_total,
    sum(driver_pay){k} AS driver_pay,
    sum(cbd_fee){k} AS cbd_fee,
    sum(tips){k} AS tips,
    count(*) FILTER (WHERE cbd_fee > 0){k} AS trips_charged,
    sum(wait_secs){k} AS wait_secs,
    count(wait_secs){k} AS trips_with_wait
"""


def tables(scale: int = 1) -> dict[str, str]:
    m = metrics(scale)
    return {
        # origin zone x destination class x day
        "zone_day": f"SELECT service, date, pu_zone, do_class, {m} FROM t GROUP BY ALL",
        # destination zone x origin class x day
        "zone_day_do": f"SELECT service, date, do_zone, pu_class, {m} FROM t GROUP BY ALL",
        # class pair x company x hour
        "class_hour": f"SELECT service, company, date, hour, pu_class, do_class, {m} FROM t GROUP BY ALL",
        # zone pair x period x month: holds the trip mix fixed for speed and price comparisons
        "od_month": f"SELECT service, month, period, pu_zone, do_zone, {m} FROM t GROUP BY ALL",
    }


TABLES = tables()


def _out(table: str, service: str, month: str) -> Path:
    return config.AGG / table / f"{service}_{month}.parquet"


def done(service: str, month: str) -> bool:
    return all(_out(t, service, month).exists() for t in [*TABLES, "trip_sample", "qc"])


def aggregate_month(service: str, month: str, classes: pd.DataFrame, keep_raw: bool = False) -> dict:
    t0 = time.time()
    path = tlc.download(service, month)
    con = duckdb.connect()
    con.sql("SET memory_limit = '8GB'")
    con.sql(f"SET temp_directory = '{config.RAW / 'duckdb_tmp'}'")
    con.register("zone_class_df", classes[["zone", "class"]])
    cols = tlc.file_columns(con, path)
    peak = ", ".join(str(h) for h in config.PEAK_HOURS)
    con.sql(
        f"""
        CREATE TEMP TABLE t AS
        SELECT s.*,
               CAST(s.pickup_ts AS DATE) AS date,
               hour(s.pickup_ts) AS hour,
               '{month}' AS month,
               CASE WHEN isodow(s.pickup_ts) >= 6 THEN 'weekend'
                    WHEN hour(s.pickup_ts) IN ({peak}) THEN 'weekday_peak'
                    ELSE 'weekday_offpeak' END AS period,
               coalesce(zp.class, 'unknown') AS pu_class,
               coalesce(zd.class, 'unknown') AS do_class
        FROM ({tlc.trips_sql(service, path, month, cols)}) s
        LEFT JOIN zone_class_df zp ON zp.zone = s.pu_zone
        LEFT JOIN zone_class_df zd ON zd.zone = s.do_zone
        """
    )
    for name, sql in TABLES.items():
        out = _out(name, service, month)
        out.parent.mkdir(parents=True, exist_ok=True)
        con.sql(f"COPY ({sql}) TO '{out}' (FORMAT parquet, COMPRESSION zstd)")

    k = config.SAMPLE_EVERY[service]
    out = _out("trip_sample", service, month)
    out.parent.mkdir(parents=True, exist_ok=True)
    con.sql(
        f"""COPY (SELECT * FROM t
                  WHERE hash(pickup_ts, pu_zone, do_zone, miles, secs) % {k} = 0)
            TO '{out}' (FORMAT parquet, COMPRESSION zstd)"""
    )

    raw_n = con.execute(tlc.raw_count_sql(service, path, month)).fetchall()[0][0]
    kept_n = con.execute("SELECT count(*) FROM t").fetchall()[0][0]
    qc = pd.DataFrame([{"service": service, "month": month, "raw_trips": raw_n,
                        "kept_trips": kept_n, "seconds": round(time.time() - t0, 1)}])
    out = _out("qc", service, month)
    out.parent.mkdir(parents=True, exist_ok=True)
    qc.to_parquet(out, index=False)
    con.close()
    if not keep_raw:
        path.unlink(missing_ok=True)
    return qc.iloc[0].to_dict()


def run(services=config.SERVICES, months=None, classes: pd.DataFrame | None = None) -> None:
    from .zones import load_classes

    classes = load_classes() if classes is None else classes
    for month in months or tlc.months():
        for service in services:
            if done(service, month):
                continue
            r = aggregate_month(service, month, classes)
            print(f"{service} {month}: {r['kept_trips']:,} of {r['raw_trips']:,} trips kept "
                  f"({r['kept_trips'] / r['raw_trips']:.1%}) in {r['seconds']}s", flush=True)


def from_sample(service: str, month: str, src: Path, raw_qc: Path) -> dict:
    """Rebuild one month's tables from the stored 1-in-K trip sample, keeping
    only metered trips and scaling counts and sums by K.

    Used for yellow taxis: metered-only trips were needed after the full
    downloads, and the TLC server was refusing most re-downloads.
    """
    k = config.SAMPLE_EVERY[service]
    con = duckdb.connect()
    con.sql(f"CREATE TEMP TABLE t AS SELECT * FROM read_parquet('{src}/{service}_{month}.parquet') "
            "WHERE standard_rate")
    for name, sql in tables(scale=k).items():
        out = _out(name, service, month)
        out.parent.mkdir(parents=True, exist_ok=True)
        con.sql(f"COPY ({sql}) TO '{out}' (FORMAT parquet, COMPRESSION zstd)")
    out = _out("trip_sample", service, month)
    out.parent.mkdir(parents=True, exist_ok=True)
    con.sql(f"COPY (SELECT * FROM t) TO '{out}' (FORMAT parquet, COMPRESSION zstd)")
    qc = pd.read_parquet(raw_qc / f"{service}_{month}.parquet")
    n = con.execute("SELECT count(*) FROM t").fetchall()[0][0]
    qc["kept_trips"] = n * k
    qc["sampled_trips"] = n
    qc.to_parquet(_out("qc", service, month), index=False)
    con.close()
    return qc.iloc[0].to_dict()
