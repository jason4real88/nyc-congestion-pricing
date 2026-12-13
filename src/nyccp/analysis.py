"""Run every estimate and write results/ (tables as CSV, headline numbers as JSON)."""
from __future__ import annotations

import gc
import json

import numpy as np
import pandas as pd

from . import config, db, incidence, models

TABLES = config.RESULTS / "tables"
LABEL = {"fhvhv": "Uber/Lyft", "yellow": "Yellow taxi"}
# Monthly event studies are drawn for these; the rest get pooled estimates only.
EVENT_OUTCOMES = ("log_mph", "rider_total_pt", "driver_pay_pt")


def _save(df: pd.DataFrame, name: str) -> pd.DataFrame:
    TABLES.mkdir(parents=True, exist_ok=True)
    df.to_csv(TABLES / f"{name}.csv", index=False, float_format="%.6g")
    return df


def coverage(con) -> dict:
    qc = con.execute(f"SELECT * FROM read_parquet('{config.AGG}/qc/*.parquet')").df()
    _save(qc.sort_values(["service", "month"]), "qc_by_month")
    return {
        "months": f"{qc['month'].min()} to {qc['month'].max()}",
        "raw_trips": int(qc["raw_trips"].sum()),
        "kept_trips": int(qc["kept_trips"].sum()),
        "by_service": qc.groupby("service")[["raw_trips", "kept_trips"]].sum().astype(int).to_dict("index"),
    }


def volume_by_period(con, service: str) -> pd.DataFrame:
    """Volume DiD separately for weekday peak, weekday off-peak and weekend trips."""
    df = con.execute(
        """
        SELECT o.month, o.period, o.pu_zone AS zone, zp.class AS pu_class, zd.class AS do_class,
               sum(o.trips) AS trips
        FROM od_month o JOIN zones zp ON zp.zone = o.pu_zone JOIN zones zd ON zd.zone = o.do_zone
        WHERE o.service = ? AND zp.class IN ('cbd', 'outside') AND zd.class IN ('cbd', 'outside')
        GROUP BY ALL
        """,
        [service],
    ).df()
    rows = []
    for period, d in df.groupby("period"):
        cells = d[["zone", "pu_class", "do_class"]].drop_duplicates()
        grid = cells.merge(pd.DataFrame({"month": sorted(d["month"].unique())}), how="cross")
        p = grid.merge(d[["zone", "do_class", "month", "trips"]], on=["zone", "do_class", "month"], how="left")
        p["trips"] = p["trips"].fillna(0)
        p["ttype"] = models.trip_type(p["pu_class"], p["do_class"])
        p["cell"] = p["zone"].astype(str) + "_" + p["do_class"]
        p["calmonth"] = p["month"].str[5:7]
        r = models.did_volume(p)
        r["period"] = period
        rows.append(r)
    return pd.concat(rows)


def raw_cbd_speed(con) -> pd.DataFrame:
    """Average door-to-door speed of trips with both ends in the CBD, by year."""
    return con.execute(
        """
        SELECT service, year(date) AS year,
               CASE WHEN isodow(date) >= 6 THEN 'weekend' ELSE 'weekday' END AS day,
               sum(miles) / (sum(secs) / 3600) AS mph, sum(trips) AS trips
        FROM class_hour
        WHERE pu_class = 'cbd' AND do_class = 'cbd' AND hour BETWEEN 6 AND 20
          AND (date < DATE '2025-01-01' OR date >= DATE '2025-01-05')
        GROUP BY ALL ORDER BY service, day, year
        """
    ).df()


def daily_series(con) -> pd.DataFrame:
    return con.execute(
        """
        SELECT service, date,
               CASE WHEN pu_class = 'cbd' OR do_class = 'cbd' THEN 'cbd' ELSE 'control' END AS grp,
               sum(trips) AS trips, sum(miles) / (sum(secs) / 3600) AS mph
        FROM class_hour
        WHERE pu_class IN ('cbd', 'outside') AND do_class IN ('cbd', 'outside')
        GROUP BY ALL ORDER BY service, grp, date
        """
    ).df()


def by_income(con) -> dict:
    """Everything that depends on neighbourhood income: the response of CBD trips
    by income quintile, and who pays the fee. Re-run alone after `nyccp income`."""
    quint = [models.annual_volume_by_quintile(models.volume_panel(con, s)).assign(service=s)
             for s in config.SERVICES]
    _save(pd.concat(quint), "did_volume_by_quintile")

    fees = incidence.fees_by_zone(con)
    _save(fees, "fees_by_zone")
    tot = incidence.total_fees(con)
    last = pd.to_datetime(tot["last_date"]).max()
    years = (last - pd.Timestamp(config.POLICY_START)).days / 365.25 + 1 / 365.25
    _save(incidence.by_group(fees, years), "incidence_by_group")
    return {
        "years": round(years, 3),
        "fees_total_usd": float(tot["fees"].sum()),
        "fees_attributed_usd": float(fees["fees"].sum()),
    }


def run_income_only() -> dict:
    con = db.connect()
    path = config.RESULTS / "summary.json"
    summary = json.loads(path.read_text()) if path.exists() else {}
    summary["incidence"] = by_income(con)
    path.write_text(json.dumps(summary, indent=2, default=str))
    from . import figures
    figures.incidence()
    figures.quintile_response()
    return summary


def run_all() -> dict:
    con = db.connect()
    summary: dict = {"coverage": coverage(con)}
    _save(daily_series(con), "daily_trips_by_group")
    _save(raw_cbd_speed(con), "raw_cbd_speed")

    # ---- volumes
    vol, vol_events, periods, annual = [], [], [], []
    for s in config.SERVICES:
        vp = models.volume_panel(con, s)
        for spec, df in [("main", models.did_volume(vp)),
                         ("trend_adjusted", models.did_volume(vp, trend=True)),
                         ("placebo_2024", models.placebo(vp, "volume"))]:
            vol.append(df.assign(service=s, spec=spec))
        for t in models.TYPES:
            vol_events.append(models.event_volume(vp, t).assign(service=s, ttype=t))
        annual.append(models.annual_volume(vp).assign(service=s))
        periods.append(volume_by_period(con, s).assign(service=s))
    _save(pd.concat(vol), "did_volume")
    _save(pd.concat(vol_events), "event_volume")
    _save(pd.concat(periods), "did_volume_by_period")

    # ---- speed, price, pay, wait (zone-pair panel)
    od, od_events = [], []
    for s in config.SERVICES:
        op = models.od_panel(con, s)
        outcomes = ["log_mph", "rider_total_pt", "fare_pt", "cbd_fee_pt"]
        if s == "fhvhv":
            outcomes += ["driver_pay_pt", "wait_min"]
        for y in outcomes:
            annual.append(models.annual_od(op, y).assign(service=s))
            od.append(models.did_od(op, y).assign(service=s, spec="main"))
            od.append(models.did_od(op, y, trend=True).assign(service=s, spec="trend_adjusted"))
            od.append(models.placebo(op, "od", y).assign(service=s, spec="placebo_2024"))
            if y in EVENT_OUTCOMES:
                for t in models.TYPES:
                    od_events.append(models.event_od(op, y, t).assign(service=s, ttype=t, outcome=y))
        summary.setdefault("od_panel", {})[s] = {"rows": len(op), "pairs": int(op["pair"].nunique()),
                                                  "share_of_2024_trips": op.attrs["weight_share_kept"]}
        del op
        gc.collect()
    od = _save(pd.concat(od), "did_od")
    _save(pd.concat(od_events), "event_od")
    annual = _save(pd.concat(annual), "annual_effects")

    # ---- pass-through: change in what riders pay / change in the fee itself
    a = annual.pivot_table(index=["service", "ttype", "quantity"], columns="outcome", values="est")
    pts = []
    for q, fee_q in [("y2025", "y2025"), ("excess_2025", "y2025"), ("y2026", "y2026")]:
        x = a.xs(q, level="quantity")
        fee = a.xs(fee_q, level="quantity")["cbd_fee_pt"]
        pt = pd.DataFrame({
            "fee_change": fee,
            "rider_total_change": x["rider_total_pt"],
            "base_fare_change": x["fare_pt"],
            "pass_through": x["rider_total_pt"] / fee,
        })
        if "driver_pay_pt" in x:
            pt["driver_pay_change"] = x["driver_pay_pt"]
        pts.append(pt.reset_index().assign(quantity=q))
    _save(pd.concat(pts), "pass_through")

    # ---- by neighbourhood income: response and incidence
    summary["incidence"] = by_income(con)
    summary["fee_check"] = _save(
        con.execute(
            "SELECT service, cbd_fee / trips_charged AS avg_fee_when_charged FROM "
            "(SELECT service, sum(cbd_fee) cbd_fee, sum(trips_charged) trips_charged FROM zone_day "
            "WHERE date >= DATE '2025-01-05' GROUP BY service)"
        ).df(), "fee_check").to_dict("records")

    (config.RESULTS / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    from . import figures
    figures.make_all()
    return summary
