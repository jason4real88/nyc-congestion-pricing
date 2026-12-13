from datetime import datetime

import duckdb
import numpy as np
import pandas as pd
import pytest

from nyccp import acs, incidence, models, tlc, zones


# ---------------------------------------------------------------- tlc

def test_months_cross_year():
    assert tlc.months("2024-11", "2025-02") == ["2024-11", "2024-12", "2025-01", "2025-02"]
    assert tlc.next_month("2025-12") == "2026-01"


def _fhvhv_rows():
    base = dict(hvfhs_license_num="HV0003", request_datetime=datetime(2025, 3, 2, 8, 0),
                PULocationID=161, DOLocationID=236, trip_miles=2.0, trip_time=900,
                base_passenger_fare=15.0, tolls=0.0, bcf=0.4, sales_tax=1.3,
                congestion_surcharge=2.75, airport_fee=0.0, cbd_congestion_fee=1.5,
                tips=2.0, driver_pay=11.0)
    good = {**base, "pickup_datetime": datetime(2025, 3, 2, 8, 5)}
    return pd.DataFrame([
        good,
        {**good, "pickup_datetime": datetime(2025, 2, 28, 23, 0)},   # previous month
        {**good, "trip_time": 30},                                     # under a minute
        {**good, "DOLocationID": 264},                                 # unknown zone
        {**good, "trip_miles": 50.0},                                  # 200 mph
        {**good, "base_passenger_fare": -1.0},                         # negative fare
    ])


def test_fhvhv_cleaning_and_rider_total(tmp_path):
    path = tmp_path / "f.parquet"
    _fhvhv_rows().to_parquet(path)
    con = duckdb.connect()
    cols = tlc.file_columns(con, path)
    out = con.execute(tlc.trips_sql("fhvhv", path, "2025-03", cols)).df()
    assert len(out) == 1
    r = out.iloc[0]
    assert r["company"] == "uber"
    assert r["rider_total"] == pytest.approx(15 + 0.4 + 1.3 + 2.75 + 1.5)
    assert r["cbd_fee"] == 1.5 and r["wait_secs"] == 300


def test_missing_fee_column_reads_as_zero(tmp_path):
    path = tmp_path / "f.parquet"
    _fhvhv_rows().drop(columns="cbd_congestion_fee").to_parquet(path)  # 2023-24 files
    con = duckdb.connect()
    out = con.execute(tlc.trips_sql("fhvhv", path, "2025-03", tlc.file_columns(con, path))).df()
    assert out["cbd_fee"].tolist() == [0.0]


# ---------------------------------------------------------------- zones

def test_label_thresholds():
    assert zones.label(0.98) == "cbd"
    assert zones.label(0.5) == "boundary"
    assert zones.label(0.01) == "outside"
    assert zones.label(np.nan) == "unknown"


def test_classify_falls_back_to_map_when_few_trips():
    lookup = pd.DataFrame({"LocationID": [1, 2, 3], "Borough": ["M"] * 3, "Zone": ["a", "b", "c"]})
    trips = pd.DataFrame({"zone": [1, 2, 3], "n_intra": [500, 500, 4], "charged_share": [0.99, 0.0, 0.0]})
    geo = pd.DataFrame({"zone": [1, 2, 3], "area_share": [0.85, 0.0, 1.0]})
    df = zones.classify(trips, geo, lookup).set_index("zone")
    assert df.loc[1, "class"] == "cbd" and df.loc[1, "class_source"] == "trips"
    assert df.loc[2, "class"] == "outside"
    assert df.loc[3, "class"] == "cbd" and df.loc[3, "class_source"] == "map"


# ---------------------------------------------------------------- acs

def test_read_table_drops_jam_values_and_other_places(tmp_path):
    p = tmp_path / "t.dat"
    p.write_text(
        "GEO_ID|B19013_E001|B19013_M001\n"
        "1400000US36061000100|-666666666|-222222222\n"
        "1400000US36061000201|52000|4000\n"
        "1400000US36001000100|70000|5000\n"  # Albany County: not NYC
    )
    df = acs.read_table(p, ["B19013_E001"])
    assert df["geoid"].tolist() == ["36061000100", "36061000201"]
    assert np.isnan(df["B19013_E001"].iloc[0]) and df["B19013_E001"].iloc[1] == 52000


def test_income_quintiles_split_residents_not_zones():
    income = pd.Series([10, 20, 30, 40, 50, 60])
    pop = pd.Series([300, 100, 100, 100, 100, 300])  # the end zones each hold 30% of people
    q = acs.income_quintile(income, pop)
    assert q.tolist() == [1, 2, 3, 3, 4, 5]


def test_airports_and_tiny_zones_are_not_neighbourhoods():
    zone = pd.Series([138, 132, 7, 43])  # LaGuardia, JFK, Astoria, a park
    pop = pd.Series([631, 99, 80000, 160])
    assert acs.residential(zone, pop).tolist() == [False, False, True, False]


# ---------------------------------------------------------------- models

def test_trip_type_and_month_index():
    t = models.trip_type(pd.Series(["cbd", "outside", "cbd", "outside"]),
                         pd.Series(["cbd", "cbd", "outside", "outside"]))
    assert t.tolist() == ["within", "into", "out_of", "control"]
    assert models.month_index(pd.Series(["2024-12", "2025-01", "2026-03"])).tolist() == [-1, 0, 14]


def _synthetic_volume(effect: float, seed: int = 0) -> pd.DataFrame:
    """60 origin zones, a CBD-bound and an elsewhere-bound cell each, 24 months."""
    rng = np.random.default_rng(seed)
    months = [f"{y}-{m:02d}" for y in (2024, 2025) for m in range(1, 13)]
    rows = []
    for z in range(60):
        size = rng.uniform(200, 2000)
        cbd_zone = z < 10
        for do_class in ("cbd", "outside"):
            for i, mo in enumerate(months):
                lam = size * (1 + 0.01 * i) * (0.6 if do_class == "cbd" else 1.0)
                treated = cbd_zone or do_class == "cbd"
                if treated and mo >= "2025-01":
                    lam *= 1 + effect
                rows.append(dict(zone=z, pu_class="cbd" if cbd_zone else "outside", do_class=do_class,
                                 month=mo, trips=rng.poisson(lam), income_quintile=1 + z % 5))
    df = pd.DataFrame(rows)
    df["ttype"] = models.trip_type(df["pu_class"], df["do_class"])
    df["cell"] = df["zone"].astype(str) + "_" + df["do_class"]
    df["rel"] = models.month_index(df["month"])
    df["calmonth"] = df["month"].str[5:7]
    return df


def test_did_volume_recovers_known_effect():
    res = models.did_volume(_synthetic_volume(-0.10)).set_index("ttype")
    assert res.loc["into", "pct"] == pytest.approx(-0.10, abs=0.01)
    assert res.loc["into", "ci_lo"] < res.loc["into", "coef"] < res.loc["into", "ci_hi"]


def test_did_volume_finds_nothing_when_nothing_happened():
    res = models.did_volume(_synthetic_volume(0.0)).set_index("ttype")
    assert abs(res.loc["into", "pct"]) < 0.01


def test_did_od_recovers_fee_in_dollars():
    rng = np.random.default_rng(1)
    rows = []
    for p in range(80):
        treated = p < 40
        base = rng.uniform(10, 40)
        for i, mo in enumerate([f"{y}-{m:02d}" for y in (2024, 2025) for m in range(1, 13)]):
            price = base + 0.05 * i + rng.normal(0, 0.2) + (1.5 if treated and mo >= "2025-01" else 0)
            rows.append(dict(pair=str(p), pu_zone=p % 20, period="weekend", month=mo,
                             ttype="into" if treated else "control", w=100.0, rider_total_pt=price))
    df = pd.DataFrame(rows)
    res = models.did_od(df, "rider_total_pt").set_index("ttype")
    assert res.loc["into", "coef"] == pytest.approx(1.5, abs=0.05)


# ---------------------------------------------------------------- incidence

def test_incidence_per_resident():
    fees = pd.DataFrame({
        "zone": [1, 2, 3], "class": ["outside", "outside", "cbd"], "income_quintile": [1, 5, 5],
        "population": [1000, 2000, 500], "households": [400, 1000, 300],
        "median_income": [40000, 150000, 160000],
        "trips": [100, 400, 300], "fees": [150.0, 600.0, 450.0],
    })
    g = incidence.by_group(fees, years=2.0).set_index("group")
    assert g.loc["Q1", "fees_per_resident_year"] == pytest.approx(150 / 1000 / 2)
    assert g.loc["Q1", "fees_pct_of_median_income"] == pytest.approx(150 / 400 / 2 / 40000 * 100)
    assert np.isnan(g.loc["Within CBD", "fees_per_resident_year"])  # not attributable to residents
    assert g["share_of_fees"].sum() == pytest.approx(1.0)


def _trending_prices(trend_per_month: float, effect: float, seed: int = 2) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    months = [f"{y}-{m:02d}" for y in (2023, 2024, 2025) for m in range(1, 13)]
    rows = []
    for p in range(80):
        treated = p < 40
        base = rng.uniform(10, 40)
        for mo in months:
            rel = (int(mo[:4]) - 2025) * 12 + int(mo[5:]) - 1
            price = base + 0.05 * rel + rng.normal(0, 0.2)
            if treated:
                price += trend_per_month * rel + (effect if mo >= "2025-01" else 0)
            rows.append(dict(pair=str(p), pu_zone=p % 20, period="weekend", month=mo, rel=rel,
                             ttype="into" if treated else "control", w=100.0, fare_pt=price))
    return pd.DataFrame(rows)


def test_trend_break_removes_a_pre_existing_trend():
    df = _trending_prices(trend_per_month=0.1, effect=0.0)
    plain = models.did_od(df, "fare_pt").set_index("ttype").loc["into", "coef"]
    adj = models.did_od(df, "fare_pt", trend=True).set_index("ttype").loc["into"]
    assert plain > 1.0                      # a 2024->2025 trend looks like an effect
    assert abs(adj["coef"]) < 0.1           # gone once the trend is modelled
    assert adj["trend_per_year"] == pytest.approx(1.2, abs=0.05)


def test_trend_break_keeps_a_real_jump():
    df = _trending_prices(trend_per_month=0.1, effect=1.5)
    adj = models.did_od(df, "fare_pt", trend=True).set_index("ttype").loc["into", "coef"]
    assert adj == pytest.approx(1.5, abs=0.1)
    placebo = models.placebo(df, "od", "fare_pt").set_index("ttype").loc["into", "coef"]
    assert placebo > 1.0                    # the placebo flags the trend


def test_event_study_is_relative_to_same_month_of_2024():
    df = _trending_prices(trend_per_month=0.0, effect=2.0)
    ev = models.event_od(df, "fare_pt", "into").set_index("month")
    assert "2024-06" not in ev.index
    assert ev.loc["2023-06", "coef"] == pytest.approx(0, abs=0.15)
    assert ev.loc["2025-06", "coef"] == pytest.approx(2.0, abs=0.15)


def test_annual_model_separates_trend_from_jump():
    df = _trending_prices(trend_per_month=0.1, effect=1.5)
    r = models.annual_od(df, "fare_pt").set_index("quantity")
    assert r.loc["pre_change", "est"] == pytest.approx(1.2, abs=0.1)
    assert r.loc["y2025", "est"] == pytest.approx(2.7, abs=0.1)        # trend + jump
    assert r.loc["excess_2025", "est"] == pytest.approx(1.5, abs=0.1)  # jump alone
    assert r.loc["excess_2025", "ci_lo"] < 1.5 < r.loc["excess_2025", "ci_hi"]
