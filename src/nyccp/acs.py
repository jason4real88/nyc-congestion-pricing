"""Neighbourhood income and car ownership for each taxi zone, from the ACS.

Source: American Community Survey 2020-2024 5-year estimates, table-based
summary files (no API key needed), by census tract:

* B19013 median household income
* B01003 total population
* B08201 households by vehicles available (E001 total, E002 none)

Tracts are mapped onto taxi zones by area overlap: a tract that is 30% inside a
zone gives that zone 30% of its population and households. Zone income is the
population-weighted mean of tract medians, an approximation of the true zone
median that is good enough for ranking zones into quintiles.
"""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import requests

from . import config

YEAR = 2024
SF_BASE = (
    "https://www2.census.gov/programs-surveys/acs/summary_file/"
    f"{YEAR}/table-based-SF/data/5YRData/acsdt5y{YEAR}-{{table}}.dat"
)
TRACTS_URL = f"https://www2.census.gov/geo/tiger/GENZ{YEAR}/shp/cb_{YEAR}_36_tract_500k.zip"
NYC_COUNTIES = ("005", "047", "061", "081", "085")  # Bronx, Kings, New York, Queens, Richmond
TABLES = {"b19013": ["B19013_E001"], "b01003": ["B01003_E001"], "b08201": ["B08201_E001", "B08201_E002"]}
RENAME = {
    "B19013_E001": "median_income",
    "B01003_E001": "population",
    "B08201_E001": "households",
    "B08201_E002": "households_no_vehicle",
}


def _get(url: str, dest: Path) -> Path:
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        with requests.get(url, stream=True, timeout=120) as r:
            r.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
    return dest


def read_table(path: Path, columns: list[str]) -> pd.DataFrame:
    """NYC tracts only. Negative values are Census 'jam' codes for missing data."""
    df = pd.read_csv(path, sep="|", usecols=["GEO_ID", *columns], dtype={"GEO_ID": str})
    df = df[df["GEO_ID"].str.startswith("1400000US36")]
    df["geoid"] = df["GEO_ID"].str[-11:]
    df = df[df["geoid"].str[2:5].isin(NYC_COUNTIES)]
    for c in columns:
        df[c] = pd.to_numeric(df[c], errors="coerce")
        df.loc[df[c] < 0, c] = np.nan
    return df.drop(columns="GEO_ID")


def tract_table(raw_dir: Path = config.RAW / "acs") -> pd.DataFrame:
    out = None
    for table, cols in TABLES.items():
        path = _get(SF_BASE.format(table=table), raw_dir / f"acsdt5y{YEAR}-{table}.dat")
        df = read_table(path, cols)
        out = df if out is None else out.merge(df, on="geoid", how="outer")
    return out.rename(columns=RENAME)


def zone_table(tracts: pd.DataFrame, zones_shp: Path, raw_dir: Path = config.RAW / "acs") -> pd.DataFrame:
    shp = _get(TRACTS_URL, raw_dir / f"cb_{YEAR}_36_tract_500k.zip")
    crs = "EPSG:2263"
    tr = gpd.read_file(shp).to_crs(crs)
    tr = tr.rename(columns={"GEOID": "geoid"})[["geoid", "geometry"]].merge(tracts, on="geoid")
    tr["tract_area"] = tr.geometry.area
    zones = gpd.read_file(zones_shp).to_crs(crs).dissolve(by="LocationID", as_index=False)
    zones = zones[["LocationID", "geometry"]].rename(columns={"LocationID": "zone"})
    ov = gpd.overlay(tr, zones, how="intersection", keep_geom_type=True)
    ov["w"] = ov.geometry.area / ov["tract_area"]
    for c in ["population", "households", "households_no_vehicle"]:
        ov[c + "_w"] = ov[c] * ov["w"]
    ov["inc_x_pop"] = ov["median_income"] * ov["population_w"]
    ov["pop_with_inc"] = ov["population_w"].where(ov["median_income"].notna(), 0)
    g = ov.groupby("zone").agg(
        population=("population_w", "sum"),
        households=("households_w", "sum"),
        households_no_vehicle=("households_no_vehicle_w", "sum"),
        inc_x_pop=("inc_x_pop", "sum"),
        pop_with_inc=("pop_with_inc", "sum"),
        n_tracts=("geoid", "nunique"),
    ).reset_index()
    g["median_income"] = g["inc_x_pop"] / g["pop_with_inc"].replace(0, np.nan)
    g["share_no_vehicle"] = g["households_no_vehicle"] / g["households"].replace(0, np.nan)
    g = g.drop(columns=["inc_x_pop", "pop_with_inc"])
    g.loc[~residential(g["zone"], g["population"]), ["median_income", "share_no_vehicle"]] = np.nan
    return g


# Zones whose trips are not made by the people the area overlap assigns to them:
# airports (travellers), and islands whose residents are a jail or shelter
# population. Their "residents" are spill-over from neighbouring tracts.
NON_RESIDENTIAL = {1: "Newark Airport", 132: "JFK Airport", 138: "LaGuardia Airport",
                   194: "Randalls Island", 199: "Rikers Island"}
MIN_RESIDENTS = 1500  # below this a zone is a park, cemetery or industrial area


def residential(zone: pd.Series, population: pd.Series) -> pd.Series:
    return ~zone.isin(list(NON_RESIDENTIAL)) & (population >= MIN_RESIDENTS)


def income_quintile(income: pd.Series, weights: pd.Series) -> pd.Series:
    """Quintiles of zones by income, each holding ~20% of residents (1 = poorest)."""
    order = income.sort_values().index
    w = weights.loc[order] / weights.loc[order].sum()
    mid = (w.cumsum() - w / 2).values  # each zone placed at the middle of its residents
    q = np.minimum((mid * 5).astype(int) + 1, 5)
    return pd.Series(q, index=order).reindex(income.index).where(income.notna())


def build(out: Path | None = None) -> pd.DataFrame:
    """Zone income table. Quintiles split the residents of zones outside the CBD
    (the people whose trips into the CBD are charged), so each holds a fifth of them."""
    from .zones import load_classes

    tracts = tract_table()
    zones = zone_table(tracts, config.REF / "taxi_zones" / "taxi_zones.shp")
    outside = zones["zone"].isin(load_classes().query("`class` == 'outside'")["zone"])
    ok = zones["median_income"].notna() & outside
    zones.loc[ok, "income_quintile"] = income_quintile(
        zones.loc[ok, "median_income"], zones.loc[ok, "population"]
    )
    out = out or config.DERIVED / "zone_income.csv"
    zones.round(4).to_csv(out, index=False)
    return zones
