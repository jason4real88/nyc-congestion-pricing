"""Who pays the CBD fee? Fees from Uber/Lyft and yellow-taxi trips, by neighbourhood income.

A trip between the CBD and somewhere else is credited to the end outside the
CBD (the rider's likely home or destination neighbourhood). A trip within the
CBD is credited to the CBD. This is an approximation: the data does not say
where riders live.
"""
from __future__ import annotations

import pandas as pd

from . import config

POST_START = config.POLICY_START.isoformat()


def fees_by_zone(con, post_start: str = POST_START) -> pd.DataFrame:
    sql = """
    WITH linked AS (
        -- outside -> CBD, credited to the pickup zone
        SELECT d.service, d.pu_zone AS zone, 'into' AS ttype,
               sum(d.trips) AS trips, sum(d.trips_charged) AS trips_charged, sum(d.cbd_fee) AS fees
        FROM zone_day d JOIN zones z ON z.zone = d.pu_zone
        WHERE z.class = 'outside' AND d.do_class = 'cbd' AND d.date >= ?
        GROUP BY ALL
        UNION ALL
        -- CBD -> outside, credited to the dropoff zone
        SELECT d.service, d.do_zone, 'out_of',
               sum(d.trips), sum(d.trips_charged), sum(d.cbd_fee)
        FROM zone_day_do d JOIN zones z ON z.zone = d.do_zone
        WHERE z.class = 'outside' AND d.pu_class = 'cbd' AND d.date >= ?
        GROUP BY ALL
        UNION ALL
        -- within the CBD, credited to the pickup zone
        SELECT d.service, d.pu_zone, 'within',
               sum(d.trips), sum(d.trips_charged), sum(d.cbd_fee)
        FROM zone_day d JOIN zones z ON z.zone = d.pu_zone
        WHERE z.class = 'cbd' AND d.do_class = 'cbd' AND d.date >= ?
        GROUP BY ALL
    )
    SELECT l.*, z.class, z.borough, z.zone_name, z.population, z.households, z.median_income,
           z.income_quintile, z.share_no_vehicle
    FROM linked l JOIN zones z USING (zone)
    """
    return con.execute(sql, [post_start] * 3).df()


def total_fees(con, post_start: str = POST_START) -> pd.DataFrame:
    return con.execute(
        "SELECT service, sum(cbd_fee) AS fees, sum(trips_charged) AS trips_charged, "
        "max(date) AS last_date FROM zone_day WHERE date >= ? GROUP BY service",
        [post_start],
    ).df()


def by_group(fees: pd.DataFrame, years: float) -> pd.DataFrame:
    """Fees and trips per resident and per household for each income quintile of
    neighbourhoods outside the CBD; trips within the CBD and trips to zones with
    no residents (airports, parks) are shown as totals only."""
    f = fees.copy()
    f["group"] = f.apply(
        lambda r: "Within CBD" if r["class"] == "cbd"
        else (f"Q{int(r['income_quintile'])}" if pd.notna(r["income_quintile"]) else "Airports, parks"),
        axis=1,
    )
    zones = f.drop_duplicates("zone").assign(x=lambda d: d["median_income"] * d["population"])
    z = zones.groupby("group")[["population", "households", "x"]].sum()
    g = f.groupby("group").agg(trips=("trips", "sum"), fees=("fees", "sum")).join(z)
    g["median_income"] = g.pop("x") / g["population"]
    g["share_of_fees"] = g["fees"] / g["fees"].sum()
    quint = g.index.str.match(r"Q\d")
    g["share_of_residents_outside_cbd"] = g["population"] / g.loc[quint, "population"].sum()
    g["trips_per_resident_year"] = g["trips"] / g["population"] / years
    g["fees_per_resident_year"] = g["fees"] / g["population"] / years
    g["fees_per_household_year"] = g["fees"] / g["households"] / years
    g["fees_pct_of_median_income"] = g["fees_per_household_year"] / g["median_income"] * 100
    per_person = ["population", "households", "median_income", "share_of_residents_outside_cbd",
                  "trips_per_resident_year", "fees_per_resident_year", "fees_per_household_year",
                  "fees_pct_of_median_income"]
    g.loc[~quint, per_person] = float("nan")
    order = ["Q1", "Q2", "Q3", "Q4", "Q5", "Within CBD", "Airports, parks"]
    return g.reindex([o for o in order if o in g.index]).reset_index()
