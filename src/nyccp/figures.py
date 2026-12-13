"""Static figures for the README (PNG, light surface).

Colours follow one fixed categorical order (blue, then orange) and a single
blue ramp for ordered groups; text stays in text greys, never series colours.
"""
from __future__ import annotations

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from . import config  # noqa: E402

FIGS = config.RESULTS / "figures"
TABLES = config.RESULTS / "tables"

SURFACE = "#ffffff"
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"
BLUE = "#257de0"
ORANGE = "#f47230"
BLUE_RAMP = ["#84b9f3", "#519ced", "#257de0", "#1b64be", "#0f4a96"]  # ordinal steps 250-650
DIVERGING = ["#1757ac", "#519ced", "#b6d5f8", "#efefef", "#f9c2c2", "#ec4647", "#b52a2b"]
SERVICE = {"fhvhv": "Uber/Lyft", "yellow": "Yellow taxi"}
TTYPE = {"into": "Into the CBD", "out_of": "Out of the CBD", "within": "Within the CBD"}

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "font.size": 10, "font.family": "sans-serif",
    "text.color": TEXT, "axes.labelcolor": TEXT_2, "xtick.color": TEXT_2, "ytick.color": TEXT_2,
    "axes.edgecolor": GRID, "axes.grid": True, "axes.axisbelow": True,
    "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
    "axes.titlesize": 11, "axes.titleweight": "semibold", "axes.titlelocation": "left",
    "legend.frameon": False, "lines.linewidth": 2,
})


def _save(fig, name: str) -> None:
    FIGS.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGS / f"{name}.png", dpi=160, bbox_inches="tight")
    plt.close(fig)


def _policy_line(ax, x) -> None:
    ax.axvline(x, color=TEXT_2, lw=1, ls=(0, (4, 3)), zorder=1)


def daily_trips() -> None:
    d = pd.read_csv(TABLES / "daily_trips_by_group.csv", parse_dates=["date"])
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8), sharey=True)
    for ax, s in zip(axes, ["fhvhv", "yellow"]):
        x = d[d["service"] == s].pivot(index="date", columns="grp", values="trips").sort_index()
        x = x.rolling(28, center=True).mean()
        base = x[x.index.year == 2024].mean()
        idx = x / base * 100
        ax.plot(idx.index, idx["cbd"], color=BLUE, label="Trips to, from or within the CBD")
        ax.plot(idx.index, idx["control"], color=ORANGE, label="Trips entirely outside the CBD")
        _policy_line(ax, pd.Timestamp(config.POLICY_START))
        ax.set_title(SERVICE[s])
        ax.xaxis.set_major_locator(mdates.YearLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        ax.axhline(100, color=TEXT_2, lw=0.8)
    axes[0].set_ylabel("Trips, 28-day average (2024 = 100)")
    axes[0].annotate("Congestion pricing\nstarts 5 Jan 2025", xy=(pd.Timestamp(config.POLICY_START), 0.04),
                     xycoords=("data", "axes fraction"), xytext=(6, 0), textcoords="offset points",
                     color=TEXT_2, fontsize=9)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.06))
    _save(fig, "daily_trips")


def event_studies() -> None:
    vol = pd.read_csv(TABLES / "event_volume.csv").assign(outcome="trips")
    od = pd.read_csv(TABLES / "event_od.csv")
    ev = pd.concat([vol, od])
    ev["date"] = pd.to_datetime(ev["month"] + "-15")
    specs = [
        ("trips", "Trips", True),
        ("log_mph", "Door-to-door speed", True),
        ("rider_total_pt", "Rider price per trip (USD)", False),
        ("driver_pay_pt", "Driver pay per trip (USD)", False),
    ]
    for s in config.SERVICES:
        rows = [sp for sp in specs if not (s == "yellow" and sp[0] == "driver_pay_pt")]
        fig, axes = plt.subplots(len(rows), 3, figsize=(11, 2.4 * len(rows)), sharex=True, squeeze=False)
        for i, (y, label, pct) in enumerate(rows):
            for j, t in enumerate(["into", "out_of", "within"]):
                ax = axes[i][j]
                e = ev[(ev["service"] == s) & (ev["outcome"] == y) & (ev["ttype"] == t)].sort_values("date")
                k = 100 if pct else 1
                ax.axvspan(pd.Timestamp("2024-01-01"), pd.Timestamp("2024-12-31"), color="#f3f3f3", lw=0)
                for seg in (e[e["month"] < "2024"], e[e["month"] >= "2025"]):
                    ax.fill_between(seg["date"], seg["ci_lo"] * k, seg["ci_hi"] * k, color=BLUE, alpha=0.18, lw=0)
                    ax.plot(seg["date"], seg["coef"] * k, color=BLUE, lw=1.6)
                ax.axhline(0, color=TEXT_2, lw=0.8)
                _policy_line(ax, pd.Timestamp(config.POLICY_START))
                ax.xaxis.set_major_locator(mdates.YearLocator())
                ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
                if i == 0:
                    ax.set_title(TTYPE[t])
                if j == 0:
                    ax.set_ylabel(label + (" (%)" if pct else ""))
        fig.suptitle(f"{SERVICE[s]}: difference from the same month of 2024 (grey), relative to trips "
                     "entirely outside the CBD; 95% CI. 2023 shows any pre-existing trend.",
                     x=0.01, ha="left", fontsize=10, color=TEXT)
        fig.tight_layout()
        _save(fig, f"event_study_{s}")


def incidence() -> None:
    g = pd.read_csv(TABLES / "incidence_by_group.csv")
    g = g[g["group"].str.match(r"Q\d")]
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.6))
    labels = [f"{r.group}\n${r.median_income / 1000:.0f}k" for r in g.itertuples()]
    for ax, col, title, fmt in [
        (axes[0], "trips_per_resident_year", "Trips to or from the CBD per resident per year", "{:.1f}"),
        (axes[1], "fees_per_resident_year", "CBD fees per resident per year (USD)", "${:.2f}"),
    ]:
        bars = ax.bar(labels, g[col], color=BLUE_RAMP[: len(g)], width=0.6, edgecolor=SURFACE, linewidth=2)
        ax.set_title(title)
        ax.grid(axis="x", visible=False)
        for b, v in zip(bars, g[col]):
            ax.annotate(fmt.format(v), (b.get_x() + b.get_width() / 2, b.get_height()),
                        xytext=(0, 3), textcoords="offset points", ha="center", color=TEXT, fontsize=9)
    axes[0].set_xlabel("Neighbourhoods outside the CBD by income quintile (each about a fifth of residents); "
                       "population-weighted median household income", loc="left")
    _save(fig, "incidence")


def quintile_response() -> None:
    """Uber/Lyft only: yellow cabs carry too few trips from the outer boroughs into
    the CBD (a few hundred sampled trips a year in Q1-Q2) for quintile estimates."""
    q = pd.read_csv(TABLES / "did_volume_by_quintile.csv")
    q = q[q["service"] == "fhvhv"]
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.4), sharey=True)
    for ax, quantity, title in [
        (axes[0], "y2025", "2025 vs 2024"),
        (axes[1], "excess_2025", "2025 change beyond the 2024 change"),
    ]:
        d = q[q["quantity"] == quantity]
        ax.errorbar(d["q"], d["est"] * 100,
                    yerr=[(d["est"] - d["ci_lo"]) * 100, (d["ci_hi"] - d["est"]) * 100],
                    fmt="o", ms=8, color=BLUE, ecolor=BLUE, elinewidth=1.8, capsize=0,
                    markeredgecolor=SURFACE, markeredgewidth=2)
        for r in d.itertuples():
            ax.annotate(f"{r.est * 100:+.1f}%", (r.q, r.ci_hi * 100), xytext=(0, 4),
                        textcoords="offset points", ha="center", color=TEXT, fontsize=9)
        ax.axhline(0, color=TEXT_2, lw=0.8)
        ax.set_xticks([1, 2, 3, 4, 5], ["Q1\npoorest", "Q2", "Q3", "Q4", "Q5\nrichest"])
        ax.set_xlim(0.5, 5.5)
        ax.grid(axis="x", visible=False)
        ax.set_title(title)
    axes[0].set_ylabel("Uber/Lyft trips into the CBD\nvs. elsewhere (%)")
    fig.suptitle("Uber/Lyft trips into the CBD relative to trips to elsewhere from the same neighbourhood, "
                 "by neighbourhood income (95% CI)", x=0.01, ha="left", fontsize=10, color=TEXT)
    fig.tight_layout()
    _save(fig, "response_by_income")


def zone_map() -> None:
    """Change in the share of each outside zone's trips that go into the CBD, 2025-26 vs 2023-24."""
    z = gpd.read_file(config.REF / "taxi_zones" / "taxi_zones.shp").dissolve(by="LocationID", as_index=False)
    classes = pd.read_csv(config.DERIVED / "zone_class.csv")[["zone", "class"]]
    from . import db

    con = db.connect()
    d = con.execute(
        """
        SELECT pu_zone AS zone, date >= DATE '2025-01-05' AS post, do_class = 'cbd' AS to_cbd,
               sum(trips) AS trips
        FROM zone_day
        WHERE do_class IN ('cbd', 'outside') AND (date < DATE '2025-01-01' OR date >= DATE '2025-01-05')
        GROUP BY ALL
        """
    ).df()
    con.close()
    p = d.pivot_table(index="zone", columns=["post", "to_cbd"], values="trips", aggfunc="sum")
    share_pre = p[(False, True)] / (p[(False, True)] + p[(False, False)])
    share_post = p[(True, True)] / (p[(True, True)] + p[(True, False)])
    pre_trips = p[(False, True)]
    chg = pd.DataFrame({"zone": p.index.values, "chg": ((share_post / share_pre - 1) * 100).values,
                        "pre_trips": pre_trips.values})
    m = z[["LocationID", "geometry"]].rename(columns={"LocationID": "zone"}).merge(classes, on="zone").merge(chg, on="zone", how="left")
    m.loc[(m["class"] != "outside") | (m["pre_trips"] < 2000), "chg"] = np.nan
    cmap = matplotlib.colors.ListedColormap(DIVERGING[::-1])  # red = fewer CBD trips
    norm = matplotlib.colors.BoundaryNorm([-40, -30, -20, -10, 10, 20, 30, 40], cmap.N)
    fig, ax = plt.subplots(figsize=(7.5, 7.5))
    m[m["chg"].isna() & (m["class"] == "outside")].plot(ax=ax, color="#f6f6f6", edgecolor=SURFACE, lw=0.4)
    m[m["chg"].notna()].plot(ax=ax, column=m.loc[m["chg"].notna(), "chg"].clip(-39, 39), cmap=cmap, norm=norm,
                             edgecolor=SURFACE, lw=0.4)
    m[m["class"] == "cbd"].plot(ax=ax, color="#9c9c9c", edgecolor=SURFACE, lw=0.4)
    m[m["class"] == "boundary"].plot(ax=ax, color="#d9d9d9", edgecolor=SURFACE, lw=0.4)
    ax.set_axis_off()
    ax.set_title("Share of each zone's trips that go into the CBD:\n2025-26 vs. 2023-24 (all services)")
    sm = matplotlib.cm.ScalarMappable(norm=norm, cmap=cmap)
    cb = fig.colorbar(sm, ax=ax, shrink=0.5, pad=0.01)
    cb.set_label("% change in share", color=TEXT_2)
    cb.outline.set_visible(False)
    ax.annotate("Grey: the CBD (dark) and boundary zones (light).\nPale: fewer than 2,000 CBD trips before.",
                (0.02, 0.02), xycoords="axes fraction", color=TEXT_2, fontsize=8)
    _save(fig, "map_cbd_share_change")
    chg.to_csv(TABLES / "zone_cbd_share_change.csv", index=False, float_format="%.6g")


def make_all() -> None:
    daily_trips()
    event_studies()
    incidence()
    quintile_response()
    zone_map()
