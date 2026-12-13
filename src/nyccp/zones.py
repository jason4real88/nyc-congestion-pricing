"""Which taxi zones are inside the congestion relief zone (the CBD)?

Two independent answers, then one rule:

1. **From the trips themselves.** A trip that starts and ends in the same zone
   pays the CBD fee only if that zone is in the CBD. So the share of 2025
   intra-zone trips that were charged tells us the zone's status directly:
   ~99% for zones inside, ~0% outside, in between for zones the 60th Street
   boundary cuts through.
2. **From the map.** The share of each zone's area inside the MTA's official
   CBD geofence.

The trip-based share decides wherever a zone has enough intra-zone trips; the
map decides otherwise. Zones cut by the boundary are labelled ``boundary`` and
left out of both treated and control groups.
"""
from __future__ import annotations

import geopandas as gpd
import pandas as pd

from . import config

NY_STATE_PLANE = "EPSG:2263"  # feet; area-preserving enough for shares


def intra_zone_charge_share(con, urls: list[str]) -> pd.DataFrame:
    files = ", ".join(f"'{u}'" for u in urls)
    return con.sql(
        f"""
        SELECT PULocationID AS zone,
               count(*) AS n_intra,
               avg((cbd_congestion_fee > 0)::INT) AS charged_share
        FROM read_parquet([{files}])
        WHERE PULocationID = DOLocationID AND PULocationID BETWEEN 1 AND 263
        GROUP BY 1
        """
    ).df()


def geofence_area_share(zones_shp, geofence_geojson) -> pd.DataFrame:
    zones = gpd.read_file(zones_shp).to_crs(NY_STATE_PLANE)
    fence = gpd.read_file(geofence_geojson).to_crs(NY_STATE_PLANE).union_all()
    zones = zones.dissolve(by="LocationID", as_index=False)  # a few zones have several rows
    share = zones.geometry.intersection(fence).area / zones.geometry.area
    return pd.DataFrame({"zone": zones["LocationID"].astype(int), "area_share": share.values})


def label(share: float, hi: float = 0.9, lo: float = 0.05) -> str:
    if pd.isna(share):
        return "unknown"
    if share >= hi:
        return "cbd"
    if share <= lo:
        return "outside"
    return "boundary"


def classify(
    trips: pd.DataFrame,
    geo: pd.DataFrame,
    lookup: pd.DataFrame,
    min_n: int = 30,
    hi: float = 0.9,
    lo: float = 0.05,
) -> pd.DataFrame:
    """One row per zone 1-263 with both shares, both labels, and the final class."""
    df = (
        lookup.rename(columns={"LocationID": "zone", "Borough": "borough", "Zone": "zone_name"})
        [["zone", "borough", "zone_name"]]
        .query("1 <= zone <= 263")
        .merge(trips, on="zone", how="left")
        .merge(geo, on="zone", how="left")
    )
    df["n_intra"] = df["n_intra"].fillna(0).astype(int)
    df["label_trips"] = [
        label(s, hi, lo) if n >= min_n else "unknown"
        for s, n in zip(df["charged_share"], df["n_intra"])
    ]
    df["label_map"] = [label(s, hi, lo) for s in df["area_share"]]
    df["class"] = df["label_trips"].where(df["label_trips"] != "unknown", df["label_map"])
    df["class_source"] = (df["label_trips"] != "unknown").map({True: "trips", False: "map"})
    return df


def load_classes(path=None) -> pd.DataFrame:
    return pd.read_csv(path or config.DERIVED / "zone_class.csv")


CLASS_MONTHS = ("2025-03", "2025-06", "2025-09", "2026-03")


def build() -> pd.DataFrame:
    """Read four post-policy months of Uber/Lyft trips remotely and classify zones."""
    import duckdb

    from . import tlc

    con = duckdb.connect()
    con.sql("INSTALL httpfs; LOAD httpfs")
    trips = intra_zone_charge_share(con, [tlc.trip_url("fhvhv", m) for m in CLASS_MONTHS])
    geo = geofence_area_share(config.REF / "taxi_zones" / "taxi_zones.shp",
                              config.REF / "cbd_geofence.geojson")
    lookup = pd.read_csv(config.REF / "taxi_zone_lookup.csv")
    df = classify(trips, geo, lookup)
    config.DERIVED.mkdir(parents=True, exist_ok=True)
    df.to_csv(config.DERIVED / "zone_class.csv", index=False)
    return df
