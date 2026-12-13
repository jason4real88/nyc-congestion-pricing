"""Difference-in-differences estimates.

Trip types (by the class of each end; trips touching a boundary zone are dropped):

* ``within``  - both ends in the CBD
* ``into``    - from outside into the CBD
* ``out_of``  - from the CBD to outside
* ``control`` - both ends outside the CBD

Every treated type is compared with ``control`` trips over the same months.

Main comparison: January 2025 - October 2026 against the same calendar months
of 2024, with treated x calendar-month effects, because the CBD and the outer
boroughs have different seasons. 2023 is kept out of the main estimate and
used to check for trends that were already under way: the event studies, a
placebo (2024 vs 2023), and a trend-break version of every estimate that adds
2023 and a treated-specific linear trend, so the coefficient measures only the
break at January 2025.

Volumes use Poisson regression (PPML) on monthly trip counts per origin zone x
destination class, so zeros are kept and exp(b) - 1 is a percent change.

Speeds, prices and pay use the zone-pair panel (pickup zone x dropoff zone x
weekday-peak / off-peak / weekend x month) with pair fixed effects, so a change
in where people travel cannot masquerade as a change in speed or price. Pairs
are weighted by their average monthly trips in 2024, fixed in advance.

Standard errors are clustered by pickup zone.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pyfixest as pf

from . import config

TYPES = ("within", "into", "out_of")
POLICY_MONTH = "2025-01"   # 27 of its 31 days are after 5 January
PLACEBO_MONTH = "2024-01"


def trip_type(pu_class: pd.Series, do_class: pd.Series) -> pd.Series:
    pu, do = pu_class.eq("cbd"), do_class.eq("cbd")
    return pd.Series(
        np.select([pu & do, ~pu & do, pu & ~do], ["within", "into", "out_of"], "control"),
        index=pu_class.index,
    )


def month_index(month: pd.Series, base: str = POLICY_MONTH) -> pd.Series:
    """Months since `base` ('2025-01' -> 0, '2024-12' -> -1)."""
    y, m = month.str[:4].astype(int), month.str[5:7].astype(int)
    by, bm = int(base[:4]), int(base[5:7])
    return (y - by) * 12 + (m - bm)


# ---------------------------------------------------------------- panels

def volume_panel(con, service: str) -> pd.DataFrame:
    """Monthly trips per origin zone x destination class, zeros filled in."""
    df = con.execute(
        """
        SELECT strftime(d.date, '%Y-%m') AS month, d.pu_zone AS zone,
               z.class AS pu_class, d.do_class, z.income_quintile, sum(d.trips) AS trips
        FROM zone_day d JOIN zones z ON z.zone = d.pu_zone
        WHERE d.service = ? AND z.class IN ('cbd', 'outside') AND d.do_class IN ('cbd', 'outside')
        GROUP BY ALL
        """,
        [service],
    ).df()
    cells = df[["zone", "pu_class", "do_class", "income_quintile"]].drop_duplicates()
    months = pd.DataFrame({"month": sorted(df["month"].unique())})
    grid = cells.merge(months, how="cross")
    df = grid.merge(df[["zone", "do_class", "month", "trips"]], on=["zone", "do_class", "month"], how="left")
    df["trips"] = df["trips"].fillna(0)
    df["ttype"] = trip_type(df["pu_class"], df["do_class"])
    df["cell"] = df["zone"].astype(str) + "_" + df["do_class"]
    df["rel"] = month_index(df["month"])
    df["calmonth"] = df["month"].str[5:7]
    return df


def od_panel(con, service: str, min_trips: int = 3, min_weight: float = 10) -> pd.DataFrame:
    """Zone-pair panel. Keeps pair-period cells averaging at least `min_weight`
    trips a month in 2024 (about 97-99% of trips) and months with at least
    `min_trips` trips."""
    df = con.execute(
        """
        SELECT o.month, o.period, o.pu_zone, o.do_zone, zp.class AS pu_class, zd.class AS do_class,
               o.trips, o.miles, o.secs, o.fare, o.rider_total, o.driver_pay, o.cbd_fee,
               o.wait_secs, o.trips_with_wait
        FROM od_month o
        JOIN zones zp ON zp.zone = o.pu_zone
        JOIN zones zd ON zd.zone = o.do_zone
        WHERE o.service = ? AND zp.class IN ('cbd', 'outside') AND zd.class IN ('cbd', 'outside')
          AND o.trips >= ?
        """,
        [service, min_trips],
    ).df()
    df["ttype"] = trip_type(df["pu_class"], df["do_class"])
    df["pair"] = df["pu_zone"].astype(str) + "_" + df["do_zone"].astype(str) + "_" + df["period"]
    df["rel"] = month_index(df["month"])
    df["log_mph"] = np.log(df["miles"] / (df["secs"] / 3600))
    for c in ["fare", "rider_total", "driver_pay", "cbd_fee"]:
        df[c + "_pt"] = df[c] / df["trips"]
    df["wait_min"] = df["wait_secs"] / df["trips_with_wait"].replace(0, np.nan) / 60
    base = df[df["month"].str.startswith("2024")].groupby("pair")["trips"].sum() / 12
    df["w"] = df["pair"].map(base)
    df = df[df["w"].notna()]
    kept = base[base >= min_weight]
    df.attrs["weight_share_kept"] = float(kept.sum() / base.sum())
    return df[df["w"] >= min_weight]


# ---------------------------------------------------------------- estimators
#
# Seasonality differs between the CBD and the outer boroughs (December in
# Midtown is its own season), so every model carries treated x calendar-month
# effects and the main comparison is each post-policy month against the same
# month of 2024. 2023 is held back as a check on pre-existing trends.

PRE_START = "2024-01"
FIRST = "2023-01"
PRE_END = "2024-12"


def _subset(df: pd.DataFrame, ttype: str, start: str = FIRST, end: str | None = None) -> pd.DataFrame:
    d = df[df["ttype"].isin([ttype, "control"]) & (df["month"] >= start)]
    if end:
        d = d[d["month"] <= end]
    d = d.copy()
    d["treated"] = (d["ttype"] == ttype).astype(int)
    d["calmonth"] = d["month"].str[5:7]
    return d


def _coef(fit, name: str) -> dict:
    t = fit.tidy().loc[name]
    return {"coef": t["Estimate"], "se": t["Std. Error"], "ci_lo": t["2.5%"], "ci_hi": t["97.5%"],
            "p": t["Pr(>|t|)"], "n_obs": fit._N}


VOL_FE = "cell + month + treated:calmonth"
OD_FE = "pair + month:period + treated:calmonth"


def did_volume(panel: pd.DataFrame, post_month: str = POLICY_MONTH, start: str = PRE_START,
               end: str | None = None, trend: bool = False) -> pd.DataFrame:
    """PPML DiD. With trend=True the sample starts in 2023 and a treated-specific
    linear trend is estimated jointly, so the coefficient is the break at the policy."""
    rows = []
    for t in TYPES:
        d = _subset(panel, t, FIRST if trend else start, end)
        if not d["treated"].any():
            continue
        d["treat_post"] = d["treated"] * (d["month"] >= post_month)
        x = "treat_post"
        if trend:
            d["treated_t"] = d["treated"] * d["rel"]
            x += " + treated_t"
        fit = pf.fepois(f"trips ~ {x} | {VOL_FE}", data=d, vcov={"CRV1": "zone"})
        r = _coef(fit, "treat_post")
        r.update(ttype=t, pct=np.expm1(r["coef"]), pct_lo=np.expm1(r["ci_lo"]), pct_hi=np.expm1(r["ci_hi"]),
                 trend_per_year=np.expm1(fit.coef()["treated_t"] * 12) if trend else np.nan)
        rows.append(r)
    return pd.DataFrame(rows)


def did_od(panel: pd.DataFrame, outcome: str, post_month: str = POLICY_MONTH, start: str = PRE_START,
           end: str | None = None, trend: bool = False) -> pd.DataFrame:
    """Zone-pair DiD. With trend=True the sample starts in 2023 and a treated-specific
    linear trend is estimated jointly, so the coefficient is the break at the policy."""
    rows = []
    for t in TYPES:
        d = _subset(panel, t, FIRST if trend else start, end).dropna(subset=[outcome])
        if not d["treated"].any():
            continue
        d["treat_post"] = d["treated"] * (d["month"] >= post_month)
        x = "treat_post"
        if trend:
            d["treated_t"] = d["treated"] * d["rel"]
            x += " + treated_t"
        fit = pf.feols(f"{outcome} ~ {x} | {OD_FE}", data=d, weights="w", vcov={"CRV1": "pu_zone"})
        r = _coef(fit, "treat_post")
        pre = d[(d["treated"] == 1) & (d["month"] < post_month) & (d["month"] >= PRE_START)]
        r.update(ttype=t, outcome=outcome,
                 trend_per_year=fit.coef()["treated_t"] * 12 if trend else np.nan,
                 pre_mean=np.average(pre[outcome], weights=pre["w"]) if len(pre) else np.nan)
        rows.append(r)
    return pd.DataFrame(rows)


def _event_dummies(d: pd.DataFrame) -> list[str]:
    """treated x month dummies for every month outside 2024 (2024 is the reference year)."""
    names = []
    for m in sorted(d["month"].unique()):
        if m.startswith("2024"):
            continue
        n = f"ev_{m[:4]}_{m[5:]}"
        d[n] = ((d["month"] == m) & (d["treated"] == 1)).astype(int)
        names.append(n)
    return names


def _event_table(fit, names: list[str], pct: bool) -> pd.DataFrame:
    t = fit.tidy().reindex(names)
    out = pd.DataFrame({
        "month": [n[3:7] + "-" + n[8:10] for n in names],
        "coef": t["Estimate"].values, "se": t["Std. Error"].values,
        "ci_lo": t["2.5%"].values, "ci_hi": t["97.5%"].values,
    })
    if pct:
        for c in ["coef", "ci_lo", "ci_hi"]:
            out[c] = np.expm1(out[c])
    return out


def event_volume(panel: pd.DataFrame, ttype: str) -> pd.DataFrame:
    """Each month vs the same month of 2024, treated relative to control (2023 = pre-trend check)."""
    d = _subset(panel, ttype)
    names = _event_dummies(d)
    fit = pf.fepois(f"trips ~ {' + '.join(names)} | {VOL_FE}", data=d, vcov={"CRV1": "zone"})
    return _event_table(fit, names, pct=True)


def event_od(panel: pd.DataFrame, outcome: str, ttype: str) -> pd.DataFrame:
    d = _subset(panel, ttype).dropna(subset=[outcome])
    names = _event_dummies(d)
    fit = pf.feols(f"{outcome} ~ {' + '.join(names)} | {OD_FE}",
                   data=d, weights="w", vcov={"CRV1": "pu_zone"})
    return _event_table(fit, names, pct=outcome.startswith("log_"))


def did_volume_by_quintile(panel: pd.DataFrame, post_month: str = POLICY_MONTH,
                           trend: bool = False) -> pd.DataFrame:
    """Trips into the CBD vs trips to elsewhere, from the same origin zone in the
    same month, by the origin zone's income quintile."""
    d = panel[(panel["pu_class"] == "outside") & panel["income_quintile"].notna()
              & (panel["month"] >= (FIRST if trend else PRE_START))].copy()
    d["into"] = (d["do_class"] == "cbd").astype(int)
    d["into_post"] = d["into"] * (d["month"] >= post_month)
    d["into_t"] = d["into"] * d["rel"]
    d["q"] = d["income_quintile"].astype(int)
    d["do_cal"] = d["do_class"] + "_" + d["month"].str[5:7]
    x = "i(q, into_post)" + (" + i(q, into_t)" if trend else "")
    fit = pf.fepois(f"trips ~ {x} | cell + zone:month + do_cal", data=d, vcov={"CRV1": "zone"})
    t = fit.tidy().reset_index()
    t = t[t["Coefficient"].str.contains("into_post")].copy()
    t["q"] = t["Coefficient"].str.extract(r"q::(\d)")[0].astype(int)
    t["pct"], t["pct_lo"], t["pct_hi"] = (np.expm1(t[c]) for c in ["Estimate", "2.5%", "97.5%"])
    return t[["q", "Estimate", "Std. Error", "pct", "pct_lo", "pct_hi"]]


def placebo(panel: pd.DataFrame, kind: str, outcome: str | None = None) -> pd.DataFrame:
    """Same design one year earlier: January 2024 onward vs the same months of 2023."""
    if kind == "volume":
        return did_volume(panel, post_month=PLACEBO_MONTH, start=FIRST, end=PRE_END)
    return did_od(panel, outcome, post_month=PLACEBO_MONTH, start=FIRST, end=PRE_END)


# ---------------------------------------------------------------- annual summary
#
# The headline table. One regression per outcome and trip type on 2023-2026,
# with 2024 as the reference year:
#
#   d2023      2023 vs 2024    (minus the pre-policy yearly change)
#   d2025q1    Jan-Mar 2025 vs the same months of 2024
#   d2025      all of 2025 vs 2024
#   d2026      Jan-Oct 2026 vs 2024
#
# and two contrasts:
#
#   pre_change  = -d2023          what happened from 2023 to 2024, before the policy
#   excess_2025 = d2025 + d2023   the 2025 change beyond the 2024 change
#
# excess_2025 is the estimate that survives a steady pre-existing trend; for an
# outcome with no trend (d2023 ~ 0) it equals d2025.

PERIODS = {
    "d2023": lambda m: m.str.startswith("2023"),
    "d2025q1": lambda m: m.isin(["2025-01", "2025-02", "2025-03"]),
    "d2025rest": lambda m: m.str.startswith("2025") & ~m.isin(["2025-01", "2025-02", "2025-03"]),
    "d2026": lambda m: m.str.startswith("2026"),
}


def _period_dummies(d: pd.DataFrame, treated_col: str = "treated") -> list[str]:
    names = []
    for name, f in PERIODS.items():
        d[name] = (f(d["month"]) & (d[treated_col] == 1)).astype(int)
        if d[name].any():  # periods missing from the data get no dummy
            names.append(name)
    return names


def _contrasts(fit, months_2025: tuple[int, int] = (3, 9)) -> dict[str, tuple[float, float]]:
    """Point estimate and SE for each reported quantity, from the fitted dummies."""
    b, V = fit.coef(), fit._vcov
    names = list(b.index)
    idx = {n: i for i, n in enumerate(names)}
    q1, rest = months_2025
    w25 = {"d2025q1": q1 / (q1 + rest), "d2025rest": rest / (q1 + rest)}

    def combo(weights: dict[str, float]) -> tuple[float, float] | None:
        if any(n not in idx for n in weights):
            return None
        v = np.zeros(len(names))
        for n, w in weights.items():
            v[idx[n]] = w
        return float(v @ b.values), float(np.sqrt(v @ V @ v))

    out = {
        "pre_change": combo({"d2023": -1.0}),
        "y2025q1": combo({"d2025q1": 1.0}),
        "y2025": combo(w25),
        "y2026": combo({"d2026": 1.0}),
        "excess_2025": combo({**w25, "d2023": 1.0}),
    }
    return {k: v for k, v in out.items() if v is not None}


def _rows(fit, base: dict, pct: bool) -> list[dict]:
    out = []
    for q, (est, se) in _contrasts(fit).items():
        lo, hi = est - 1.96 * se, est + 1.96 * se
        if pct:
            est, lo, hi = np.expm1(est), np.expm1(lo), np.expm1(hi)
        out.append({**base, "quantity": q, "est": est, "ci_lo": lo, "ci_hi": hi, "se_raw": se})
    return out


def annual_volume(panel: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for t in TYPES:
        d = _subset(panel, t)
        if not d["treated"].any():
            continue
        x = _period_dummies(d)
        fit = pf.fepois(f"trips ~ {' + '.join(x)} | {VOL_FE}", data=d, vcov={"CRV1": "zone"})
        rows += _rows(fit, {"ttype": t, "outcome": "trips"}, pct=True)
    return pd.DataFrame(rows)


def annual_od(panel: pd.DataFrame, outcome: str) -> pd.DataFrame:
    rows = []
    for t in TYPES:
        d = _subset(panel, t).dropna(subset=[outcome])
        if not d["treated"].any():
            continue
        x = _period_dummies(d)
        fit = pf.feols(f"{outcome} ~ {' + '.join(x)} | {OD_FE}", data=d, weights="w",
                       vcov={"CRV1": "pu_zone"})
        pre = d[(d["treated"] == 1) & d["month"].str.startswith("2024")]
        rows += _rows(fit, {"ttype": t, "outcome": outcome,
                            "mean_2024": np.average(pre[outcome], weights=pre["w"])},
                      pct=outcome.startswith("log_"))
    return pd.DataFrame(rows)


def annual_volume_by_quintile(panel: pd.DataFrame) -> pd.DataFrame:
    """CBD-bound vs other trips from the same origin zone and month, by income quintile."""
    d = panel[(panel["pu_class"] == "outside") & panel["income_quintile"].notna()].copy()
    d["q"] = d["income_quintile"].astype(int)
    d["do_cal"] = d["do_class"] + "_" + d["month"].str[5:7]
    rows = []
    for q in sorted(d["q"].unique()):
        dq = d[d["q"] == q].copy()
        dq["treated"] = (dq["do_class"] == "cbd").astype(int)
        x = _period_dummies(dq)
        fit = pf.fepois(f"trips ~ {' + '.join(x)} | cell + zone:month + do_cal", data=dq,
                        vcov={"CRV1": "zone"})
        rows += _rows(fit, {"q": q, "outcome": "trips_into_cbd"}, pct=True)
    return pd.DataFrame(rows)
