"""Build the data files behind the static explorer in docs/ (GitHub Pages).

Everything comes from tables this project already produces: the aggregate
parquet files in data/agg (run `nyccp aggregate` first), the zone table in the
DuckDB file, and the CSVs in results/tables. Nothing is re-estimated here.

    .venv/bin/python analysis/build_site.py

Writes docs/data/: zone shapes, per-zone monthly trip series for the map,
the event-study and income tables for the charts, the text-to-SQL eval for the
question browser, and small parquet tables for the in-browser SQL playground.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import duckdb
import geopandas as gpd
import pandas as pd
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.polygon import orient

from nyccp import config, db

OUT = config.ROOT / "docs" / "data"
TABLES = config.RESULTS / "tables"
METRICS = ["trips", "miles", "secs", "fare", "rider_total", "driver_pay", "cbd_fee",
           "tips", "trips_charged", "wait_secs", "trips_with_wait"]


def _clean(v):
    """JSON-safe scalar: NaN/NA become null, numpy types become Python ones."""
    if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NA:
        return None
    if hasattr(v, "item"):
        v = v.item()
        if isinstance(v, float) and math.isnan(v):
            return None
    return v


def _records(df: pd.DataFrame) -> list[dict]:
    return [{k: _clean(v) for k, v in row.items()} for row in df.to_dict("records")]


def _write_json(name: str, obj) -> None:
    path = OUT / name
    path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
    print(f"{name:28s} {path.stat().st_size / 1e3:8.1f} kB")


def _clockwise(geom):
    """d3-geo treats a counter-clockwise ring as 'everything but this', so wind exteriors clockwise."""
    if isinstance(geom, Polygon):
        return orient(geom, sign=-1.0)
    if isinstance(geom, MultiPolygon):
        return MultiPolygon([orient(p, sign=-1.0) for p in geom.geoms])
    return geom


def _geojson(g: gpd.GeoDataFrame, props) -> dict:
    gj = json.loads(g.to_json(drop_id=True))

    def rnd(c):
        return [rnd(x) for x in c] if isinstance(c[0], list) else [round(c[0], 5), round(c[1], 5)]

    for f in gj["features"]:
        f["geometry"]["coordinates"] = rnd(f["geometry"]["coordinates"])
        f["properties"] = props(f["properties"])
    return gj


def zone_shapes() -> None:
    """Taxi-zone polygons in lon/lat, simplified to about 20 m, with 5-decimal coordinates."""
    g = gpd.read_file(config.REF / "taxi_zones" / "taxi_zones.shp")
    g = g.dissolve(by="LocationID", as_index=False)[["LocationID", "geometry"]]
    g["geometry"] = g.geometry.simplify(60)  # source CRS is in feet
    g = g.to_crs(4326).rename(columns={"LocationID": "zone"})
    g["geometry"] = g.geometry.apply(_clockwise)
    _write_json("zones.geojson", _geojson(g, lambda p: {"zone": int(p["zone"])}))

    cbd = gpd.read_file(config.REF / "cbd_geofence.geojson").to_crs(4326)
    cbd["geometry"] = cbd.geometry.apply(_clockwise)
    _write_json("cbd_geofence.geojson", _geojson(cbd[["geometry"]], lambda p: {}))


def zone_table(con: duckdb.DuckDBPyConnection) -> None:
    z = con.sql("SELECT * FROM zones ORDER BY zone").df()
    _write_json("zones.json", _records(z))


def sql_tables(con: duckdb.DuckDBPyConnection) -> None:
    """Monthly and daily roll-ups small enough to query in the browser."""
    sums = ", ".join(f"sum({m}) AS {m}" for m in METRICS)
    agg = config.AGG
    queries = {
        "zones": "SELECT * FROM zones ORDER BY zone",
        "zone_month": f"""
            SELECT service, strftime(date, '%Y-%m') AS month, pu_zone, do_class, {sums}
            FROM read_parquet('{agg}/zone_day/*.parquet') GROUP BY ALL ORDER BY service, pu_zone, do_class, month""",
        "zone_month_do": f"""
            SELECT service, strftime(date, '%Y-%m') AS month, do_zone, pu_class, {sums}
            FROM read_parquet('{agg}/zone_day_do/*.parquet') GROUP BY ALL ORDER BY service, do_zone, pu_class, month""",
        "class_day": f"""
            SELECT service, company, date, pu_class, do_class, {sums}
            FROM read_parquet('{agg}/class_hour/*.parquet') GROUP BY ALL ORDER BY service, company, pu_class, do_class, date""",
        "class_month_hour": f"""
            SELECT service, company, strftime(date, '%Y-%m') AS month,
                   CASE WHEN isodow(date) >= 6 THEN 'weekend' ELSE 'weekday' END AS day_type,
                   hour, pu_class, do_class, {sums}
            FROM read_parquet('{agg}/class_hour/*.parquet') GROUP BY ALL
            ORDER BY service, company, pu_class, do_class, day_type, hour, month""",
    }
    # Browsers read BIGINT as BigInt and sum(BIGINT) as a 128-bit decimal, which display
    # badly; counts become DOUBLE (exact far beyond these totals) and ids become INTEGER.
    casts = {
        "zones": "CAST(zone AS INTEGER) AS zone, CAST(income_quintile AS INTEGER) AS income_quintile",
        "zone_month": "CAST(pu_zone AS INTEGER) AS pu_zone",
        "zone_month_do": "CAST(do_zone AS INTEGER) AS do_zone",
        "class_month_hour": "CAST(hour AS INTEGER) AS hour",
    }
    counts = "CAST(trips AS DOUBLE) AS trips, CAST(trips_charged AS DOUBLE) AS trips_charged, " \
             "CAST(trips_with_wait AS DOUBLE) AS trips_with_wait"
    for name, q in queries.items():
        path = OUT / f"{name}.parquet"
        repl = ", ".join(x for x in (casts.get(name), counts if name != "zones" else None) if x)
        q = f"SELECT * REPLACE ({repl}) FROM ({q})"
        con.execute(f"COPY ({q}) TO '{path}' (FORMAT parquet, COMPRESSION zstd, COMPRESSION_LEVEL 19)")
        n = con.execute(f"SELECT count(*) FROM '{path}'").fetchall()[0][0]
        print(f"{path.name:28s} {path.stat().st_size / 1e3:8.1f} kB  {n:,} rows")


def map_series(con: duckdb.DuckDBPyConnection) -> None:
    """Monthly trips per zone: pickups, pickups bound for the CBD, and dropoffs."""
    pu = con.execute(f"SELECT service, month, pu_zone AS zone, do_class, trips FROM '{OUT}/zone_month.parquet'").df()
    do = con.execute(f"SELECT service, month, do_zone AS zone, trips FROM '{OUT}/zone_month_do.parquet'").df()
    months = sorted(pu["month"].unique())
    idx = {m: i for i, m in enumerate(months)}
    series: dict = {}
    frames = {
        "pu": pu.groupby(["service", "zone", "month"], as_index=False)["trips"].sum(),
        "pu_cbd": pu[pu["do_class"] == "cbd"].groupby(["service", "zone", "month"], as_index=False)["trips"].sum(),
        "do": do.groupby(["service", "zone", "month"], as_index=False)["trips"].sum(),
    }
    for key, f in frames.items():
        for (s, z), g in f.groupby(["service", "zone"]):
            arr = [0] * len(months)
            for m, t in zip(g["month"], g["trips"]):
                arr[idx[m]] = int(t)
            series.setdefault(s, {}).setdefault(key, {})[str(int(z))] = arr
    _write_json("zone_month.json", {"months": months, "series": series})


def results_tables() -> None:
    ev_vol = pd.read_csv(TABLES / "event_volume.csv").assign(outcome="trips")
    ev_od = pd.read_csv(TABLES / "event_od.csv")
    ev = pd.concat([ev_vol, ev_od], ignore_index=True)
    ev = ev[["service", "ttype", "outcome", "month", "coef", "ci_lo", "ci_hi"]]
    _write_json("event_study.json", _records(ev))

    q = pd.read_csv(TABLES / "did_volume_by_quintile.csv")
    _write_json("quintile.json", _records(q[["service", "q", "outcome", "quantity", "est", "ci_lo", "ci_hi"]]))

    inc = pd.read_csv(TABLES / "incidence_by_group.csv")
    _write_json("incidence.json", _records(inc))

    ann = pd.read_csv(TABLES / "annual_effects.csv")
    _write_json("annual_effects.json", _records(ann[["service", "ttype", "outcome", "quantity", "est", "ci_lo", "ci_hi", "mean_2024"]]))

    summary = json.loads((config.RESULTS / "summary.json").read_text())
    _write_json("summary.json", summary)


def ask_eval() -> None:
    gold = {q["id"]: q for q in json.loads((config.DATA / "gold" / "ask_questions.json").read_text())}
    rows = []
    for model in ("claude-haiku-5-5", "claude-opus-5-5"):
        e = pd.read_csv(TABLES / f"ask_eval_{model}.csv")
        for r in e.to_dict("records"):
            rows.append({
                "id": int(r["id"]), "model": model, "category": r["category"], "question": r["question"],
                "correct": bool(r["correct"]), "sql": _clean(r["sql"]), "explanation": _clean(r["explanation"]),
                "error": _clean(r["error"]), "cost_usd": _clean(r["cost_usd"]), "seconds": _clean(r["seconds"]),
                "gold_sql": gold.get(int(r["id"]), {}).get("gold_sql"),
            })
    _write_json("ask_eval.json", rows)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    con = db.connect()
    zone_shapes()
    zone_table(con)
    sql_tables(con)
    map_series(con)
    results_tables()
    ask_eval()


if __name__ == "__main__":
    main()
