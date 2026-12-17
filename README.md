# Who Paid for NYC Congestion Pricing?

**[Interactive explorer](https://jason4real88.github.io/nyc-congestion-pricing/)**: a zone map, the event studies, the findings table, effects by neighbourhood income, and SQL over the trip roll-ups in your browser (DuckDB-WASM).

Since 5 January 2025, Uber/Lyft trips that start, end or pass through Manhattan below 60th Street (the central business district, CBD) carry a $1.50 congestion fee, and yellow-taxi trips $0.75. This project uses every yellow-taxi and Uber/Lyft trip from January 2023 to October 2026 (1.09 billion trips) to ask four things: what the fee did to trips, speeds and prices; how much of it riders paid; which neighbourhoods changed how they travel; and whose trips the fee money comes from. A third part puts a Claude-based assistant in front of the data so the same questions can be asked in plain English, and scores it against hand-checked answers.

## Findings

Every estimate compares trips that touch the CBD with trips that never enter it. "Beyond trend" means the 2025 change minus the change already under way between 2023 and 2024 (see [Method](#method)). Uber/Lyft, 2025 against 2024, with 95% confidence intervals:

| Beyond trend, 2025 | Into the CBD | Out of the CBD | Within the CBD |
|---|---|---|---|
| Trips | −2.0% [−3.2, −0.8] | −2.3% [−3.4, −1.1] | −1.0% [−2.2, +0.2] |
| Door-to-door speed | +2.8% [+2.3, +3.4] | +2.6% [+2.2, +3.0] | +2.6% [+2.3, +3.0] |
| CBD fee charged per trip | $1.44 | $1.45 | $1.46 |
| What the rider pays per trip (excl. tips) | +$0.51 [−0.71, +1.73] | +$0.28 [−0.05, +0.60] | +$2.13 [+1.98, +2.28] |
| Base fare per trip | −$0.72 [−1.70, +0.26] | −$0.78 [−1.04, −0.53] | +$0.56 [+0.43, +0.69] |
| Driver pay per trip | +$0.03 [−0.06, +0.11] | +$0.08 [+0.00, +0.16] | +$0.35 [+0.26, +0.43] |
| Wait for pickup (minutes) | −0.03 [−0.14, +0.08] | −0.25 [−0.31, −0.20] | −0.35 [−0.40, −0.31] |

**1. On trips within the CBD, riders paid more than the fee.** The average Uber/Lyft trip inside the zone was charged $1.46, and what riders paid rose $2.13 beyond trend, a pass-through of 1.45. The base fare rose $0.56 on top of the fee, and driver pay rose $0.35. Without the trend adjustment (2025 against 2024) the rise is $3.09, a pass-through of 2.1, so the conclusion does not depend on the adjustment. Yellow cabs, whose fares are set by the meter, passed on less: +$0.57 on a $0.73 fee. Their metered fare fell $0.27, consistent with faster trips running up less slow-traffic time on the meter.

**2. For trips across the boundary, the answer depends on the trend.** Uber/Lyft riders going into or out of the CBD paid $3.08–3.38 more per trip in 2025 than in 2024, relative to riders elsewhere, but those prices had already risen $2.8 between 2023 and 2024. Beyond that trend the rise is only $0.28–0.51 and the base fare fell about $0.75, which would mean Uber and Lyft absorbed most of the fee on these longer trips. The two readings bracket the answer, and this data cannot choose between them.

![Uber/Lyft event studies](results/figures/event_study_fhvhv.png)

**3. Traffic got faster, and the gain faded.** Door-to-door speeds on trips touching the CBD rose 2.6–2.8% beyond trend for Uber/Lyft and 4.5–5.4% for yellow cabs, relative to trips elsewhere. The gain was largest in the first months and was gone by 2026 (Uber/Lyft −1.7% to +1.2% against 2024). It is well below the rise of about 11% in road speeds inside the zone reported in [NBER Working Paper 33584](https://www.nber.org/papers/w33584), which uses route travel times. Door-to-door times include pickup and dropoff and, for trips across the boundary, the part of the journey outside the zone; and if traffic outside the zone also sped up, comparing against those trips understates the gain. Waits for an Uber/Lyft pickup inside the CBD fell by 0.35 minutes, 8% of the 2024 average.

**4. Fewer trips, but mostly a decline that was already under way.** Uber/Lyft trips touching the CBD fell 6.6–10.1% relative to other trips in 2025, but they had already fallen 4.4–9.2% relative to other trips in 2024, before the fee. Beyond trend the drop is 2.0% into the CBD, 2.3% out of it, and 1.0% (not significant) within it. For yellow cabs no change can be told apart from zero.

![Daily trips](results/figures/daily_trips.png)

**5. The poorest neighbourhoods cut back most, and the richest pay most.** Beyond trend, Uber/Lyft trips into the CBD from the poorest fifth of neighbourhoods fell 6.6% [−8.5, −4.6] relative to the same neighbourhoods' trips elsewhere. From the richest fifth they rose 2.4% [+0.6, +4.4], and the three groups in between fall in order.

![Response by neighbourhood income](results/figures/response_by_income.png)

In dollars, though, the fee falls mostly on richer neighbourhoods, because their residents take far more trips to and from the CBD. Residents of the richest fifth paid $15.33 each per year in fees on such trips, against $3.27 in the poorest fifth. Against income the amounts are small everywhere: 0.028% and 0.019% of median household income. Over the 22 months, taxi and Uber/Lyft riders paid $245.5 million in CBD fees. Of the $211.2 million that can be placed, 52% came from trips that never left the CBD, 20% from the richest fifth of neighbourhoods, 4% from the poorest fifth, and 11% from trips to airports and parks. Of the remaining $34 million, $31 million was on trips touching the zones the boundary cuts through, and $4 million on trips that pass through the CBD between two zones outside it.

![Who pays](results/figures/incidence.png)

### Limitations

- **Pre-existing trends.** Uber/Lyft trips and prices touching the CBD were already moving relative to trips elsewhere in 2023–24. "Beyond trend" assumes the 2024 change would have repeated in 2025. Both that and the plain 2025-vs-2024 change are reported; where they differ, as for prices on trips across the boundary, the truth is probably between them.
- **Comparison trips may be affected too.** Trips outside the CBD share roads with diverted traffic, so every estimate is relative to them, not absolute.
- **Zones, not people.** The TLC reports taxi zones, not addresses, and nothing about riders. Neighbourhood income is not rider income, and richer neighbourhoods also tend to be closer to the CBD.
- **Yellow cabs** are measured from a 1-in-40 sample of metered trips (see [Data](#data)), which is too thin to split by neighbourhood income.
- **Only for-hire trips.** The toll on private cars, the largest part of congestion-pricing revenue, is not in this data.

## Data

| Source | What | Used for |
|---|---|---|
| [NYC TLC trip records](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page), Jan 2023 – Oct 2026 | Every yellow-taxi and Uber/Lyft (high-volume FHV) trip: pickup and dropoff zone, time, miles, fare components, driver pay, CBD fee | Everything |
| [MTA CBD geofence](https://data.ny.gov/Transportation/MTA-Central-Business-District-Geofence-Beginning-J/srxy-5nxn) | Official boundary of the congestion relief zone | Checking which taxi zones are inside |
| [ACS 2020–2024 5-year](https://www.census.gov/programs-surveys/acs/data/summary-file.html), census tracts | Median household income (B19013), population (B01003), households without a car (B08201) | Neighbourhood income per taxi zone |

The raw trip files come to about 25 GB, more than the free space on the laptop this was built on, so `nyccp aggregate` downloads one month at a time, reduces it with DuckDB to small aggregate tables (about 0.6 GB in total), and deletes the raw file. Trips with impossible times, distances, speeds or fares are dropped: 4.4% of Uber/Lyft trips.

**Yellow cabs: metered trips only.** Yellow cabs also carry flat-fare airport trips, negotiated fares and trips out of the city. In 2025 the number of non-metered yellow trips in the outer boroughs jumped, and the metered share of yellow trips that never enter the CBD fell from about 74% to 50%. That would change the comparison group for reasons that have nothing to do with the fee, so yellow trips are limited to the standard metered rate. The TLC server throttled repeat downloads while this was being fixed, so the yellow tables were rebuilt from a deterministic 1-in-40 sample of trips kept from the first pass (3.07 million metered trips, each counted 40 times). `nyccp aggregate` on a fresh machine processes every trip and should give similar estimates with narrower intervals.

**Which zones are "in the CBD"?** The TLC reports trips by taxi zone, not by street, so each zone has to be placed inside or outside the boundary at 60th Street. The trip data answers this itself: a trip that starts and ends in the same zone pays the CBD fee only if that zone is inside. In four months of 2025–26 Uber/Lyft data, 93.5–98.9% of such trips were charged in 37 zones and at most 3.6% in 208 others. Six zones the boundary cuts through (Lincoln Square East and West, Lenox Hill East and West, Upper East Side South, Central Park) fall in between and are left out of the comparisons. The MTA's official geofence agrees: no zone that the trips put inside lies outside it, or the reverse (nine inside zones are only 79–88% inside the geofence by area, because the FDR Drive, the West Side Highway and the water along their edges are excluded from the zone). The geofence decides only for the 12 zones with too few trips to tell: parks, islands and Newark Airport come out outside, and Battery Park, 9% inside, joins the boundary group.

## Method

**Design: difference-in-differences.** Trips that touch the CBD (into it, out of it, or within it) are compared with trips that never enter it, before and after 5 January 2025. Both groups share the same weather, holidays, fare rules and economy, so a gap that opens between them in January 2025 is attributed to the policy.

| Outcome | Unit of analysis | Model |
|---|---|---|
| Trip volume | origin zone × destination class × month | Poisson (PPML) with cell and month fixed effects |
| Speed, rider price, base fare, driver pay, wait time | pickup zone × dropoff zone × time period (weekday peak / off-peak / weekend) × month | Weighted least squares with zone-pair and month × period fixed effects; weights fixed at each pair's average monthly trips in 2024 |

Zone-pair fixed effects matter: if people stopped taking short trips into Midtown but kept taking long ones, average fares would rise even if no price changed. Comparing the *same* pair of zones before and after removes that. Pairs averaging fewer than 10 trips a month in 2024 are dropped, which removes about a third of the rows but only 1–3% of the trips.

The CBD has its own seasons (December in Midtown is unlike December in Queens), so every model includes treated × calendar-month effects: each period is compared with the same months of 2024. Standard errors are clustered by pickup zone.

**Main estimate: year effects, and the change beyond trend.** For treated trips the model estimates one effect each for 2023, January–March 2025, April–December 2025 and January–October 2026, all against 2024. Three numbers come out of it:

- **2025 vs 2024**: the two 2025 effects, weighted 3:9 by months.
- **The pre-existing change**: 2024 against 2023, the same comparison one year before the fee.
- **Beyond trend**: the first minus the second, what changed in 2025 beyond a repeat of the 2024 change. This is the headline number, because for Uber/Lyft the gap between the groups was already moving: trips touching the CBD fell 4–9% relative to other trips in 2024, and their prices rose $1–3.

**Other checks.**

1. **Event studies:** one coefficient per month, each against the same month of 2024. The 2023 months show whether the gap was already moving, and the 2025–26 months show whether an effect appears suddenly in January 2025 or builds up.
2. **Placebo:** the same model one year earlier, 2024 against 2023 with a pretend start in January 2024. It finds "effects" for most outcomes: Uber/Lyft trips touching the CBD fell 4–9% and their prices rose $1–3, and yellow-cab speeds on those trips fell 1–2.5%. Only yellow-cab trip volumes show nothing. This is why the headline subtracts the 2024 change.
3. **Trend-break model:** 2023–2026 with a separate linear trend for treated trips, so the coefficient measures only the jump at January 2025. This understates effects that build up or fade over time, which the event studies show the speed effect does, so it is kept as a check only.

**Pass-through.** The fee is a separate line on the receipt, but base fares can move too. Pass-through = (change in what riders pay, excluding tips) ÷ (change in the fee charged), both from the same model. A value of 1 means riders bear exactly the fee.

**Who pays.** Fees on trips between the CBD and elsewhere are credited to the end outside the CBD. Neighbourhoods outside the CBD are grouped into income quintiles that each hold a fifth of their 7.5 million residents. Census tracts are spread over taxi zones by area, which gives airports and a few islands "residents" that are really overspill from neighbouring tracts. So the three airports, Rikers Island and Randalls Island (a jail and shelters), and zones with fewer than 1,500 residents (parks, cemeteries, industrial areas) are not counted as neighbourhoods. Trips that stay inside the CBD and trips to those places are reported as totals only. This shows where fee-paying trips come from, not who the riders are: the data has no information about riders.

**Response by income.** For each origin zone outside the CBD, trips into the CBD are compared with the same zone's trips elsewhere, by month, with the same year effects as above, separately for each income quintile. Comparing within a zone removes anything that changes the zone's travel overall, such as a new subway line or a change in its population.

## Plain-English questions (Part 3)

`nyccp ask "..."` sends the question and the documented schema to Claude, which writes one DuckDB query. The query must be a single `SELECT` with no file, network or settings access, and runs on a read-only connection with a row limit and a timeout. If it fails, the error goes back once for a fix.

The assistant is scored on 32 hand-written questions (`data/gold/ask_questions.json`), each with a gold query written and checked by hand. Two ask for things the data cannot answer (bike trips; the income of riders rather than of neighbourhoods), and the right answer is to decline. A result counts as correct when it holds the same rows as the gold result, ignoring column names, column order, row order and extra columns, with numbers equal to a relative 10⁻⁴.

| Model (effort: medium) | Correct | Cost for 32 questions | Median time per question |
|---|---|---|---|
| Claude Haiku 5.5 | 31 / 32 | $0.008 | 2.0 s |
| Claude Opus 5.5 | 31 / 32 | $0.18 | 2.6 s |

Both declined the two unanswerable questions. The misses:

- **Haiku, weekday peak speed:** it read "peak (pickup 6-9am and 4-7pm)" in the schema notes as ending at 9:00, but the data defines peak as pickups from 6:00 to 9:59 and 4:00 to 7:59. That was an ambiguous schema description, not a model error. The description now lists the hours, but the scores above are from the run before that change.
- **Opus, income inside vs outside the CBD:** the numbers were right, but it added a third row for the boundary zones, which the question did not ask for.

The first scoring also marked a correct Haiku answer wrong because it returned the year as text ('2024'). The grader now treats numeric text as a number, and `nyccp evaluate-ask --rescore` re-grades a saved run without calling the API. At these scores, Haiku answers this kind of question as well as Opus for about one twentieth of the cost.

## Reproduce

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[ask,dev]"
nyccp zones        # taxi zone classes (reads four 2025-26 months remotely)
nyccp income       # ACS income per taxi zone
nyccp aggregate    # ~25 GB download, one month at a time; hours (the TLC server throttles)
nyccp db           # DuckDB views over the aggregates
nyccp analyze      # every estimate, table and figure in results/ (several hours on a laptop)
nyccp analyze --income-only   # just the income-dependent parts, after re-running `nyccp income`
pytest -q          # unit tests, including recovery of known effects from simulated data
python analysis/build_site.py   # data files for the explorer in docs/ (GitHub Pages)

export ANTHROPIC_API_KEY=...   # only for the commands below
nyccp ask "How much did Uber/Lyft riders pay in CBD fees in 2025?"
nyccp evaluate-ask --model claude-haiku-5-5   # writes results/tables/ask_eval_<model>.csv
nyccp evaluate-ask --model claude-opus-5-5
```

Built with [Claude Code](https://www.anthropic.com/claude-code).
