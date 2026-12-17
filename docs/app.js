import * as d3 from "https://cdn.jsdelivr.net/npm/d3@7.9.0/+esm";

/* ---------- small helpers ---------- */
const D = "data/";
const tooltip = document.getElementById("tooltip");
const SVC = { fhvhv: "Uber/Lyft", yellow: "Yellow taxi", both: "Both" };
const TTYPE = { into: "Into the CBD", out_of: "Out of the CBD", within: "Within the CBD" };
const CLASS = { cbd: "Inside the CBD", boundary: "Cut by the CBD boundary", outside: "Outside the CBD" };
const fmtInt = d3.format(",.0f");
const fmtSI = (v) => (Math.abs(v) >= 1e6 ? d3.format(".3~s")(v).replace("G", "B") : d3.format(",.0f")(v));
const sign = (v) => (v > 0 ? "+" : v < 0 ? "−" : "");
const fmtPct = (v, d = 1) => `${sign(+v.toFixed(d))}${Math.abs(v).toFixed(d)}%`;
const fmtPP = (v, d = 1) => `${sign(+v.toFixed(d))}${Math.abs(v).toFixed(d)} pts`;
const fmtUSD = (v, d = 2) => `${sign(+v.toFixed(d))}$${Math.abs(v).toFixed(d)}`;
const darkMode = matchMedia("(prefers-color-scheme: dark)");

function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null) e.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  return e;
}

function seg(id, options, value, onChange) {
  const root = document.getElementById(id);
  root.setAttribute("role", "group");
  const buttons = options.map(([v, label]) => {
    const b = el("button", { type: "button", "aria-pressed": String(v === value), text: label });
    b.dataset.value = v;
    b.addEventListener("click", () => {
      if (b.disabled) return;
      buttons.forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      onChange(v);
    });
    return b;
  });
  root.replaceChildren(...buttons);
  return {
    set: (v) => buttons.forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.value === v))),
    disable: (v, flag) => buttons.filter((x) => x.dataset.value === v).forEach((x) => (x.disabled = flag)),
  };
}

function showTip(evt, nodes) {
  tooltip.replaceChildren(...nodes);
  tooltip.style.display = "block";
  const pad = 14;
  const r = tooltip.getBoundingClientRect();
  let x = evt.clientX + pad;
  let y = evt.clientY + pad;
  if (x + r.width > innerWidth - 8) x = evt.clientX - r.width - pad;
  if (y + r.height > innerHeight - 8) y = evt.clientY - r.height - pad;
  tooltip.style.left = `${x}px`;
  tooltip.style.top = `${y}px`;
}
const hideTip = () => (tooltip.style.display = "none");
const tipTitle = (t) => el("div", { class: "t-title", text: t });
const tipSub = (t) => el("div", { class: "t-sub", text: t });
const tipRow = (value, label, color) =>
  el("div", { class: "t-row" },
    color ? el("span", { class: "key", style: `background:${color}` }) : null,
    el("b", { text: value }), el("span", { class: "t-sub", text: label }));

/* ---------- data ---------- */
const files = ["zones.geojson", "cbd_geofence.geojson", "zones.json", "zone_month.json", "event_study.json",
  "quintile.json", "incidence.json", "annual_effects.json", "summary.json", "ask_eval.json"];
const [geo, cbdGeo, zones, zm, evRows, quint, incidence, annual, summary, askRows] =
  await Promise.all(files.map((f) => d3.json(D + f)));
const zoneById = new Map(zones.map((z) => [z.zone, z]));
const months = zm.months;
const monthIdx = new Map(months.map((m, i) => [m, i]));
const monthDate = (m) => new Date(+m.slice(0, 4), +m.slice(5, 7) - 1, 15);
const monthDates = months.map(monthDate);
const POLICY = new Date(2025, 0, 5);
const fmtMonth = d3.timeFormat("%b %Y");

/* ---------- headline tiles ---------- */
function renderTiles() {
  const ann = (s, t, o, q) => annual.find((r) => r.service === s && r.ttype === t && r.outcome === o && r.quantity === q);
  const paid = ann("fhvhv", "within", "rider_total_pt", "excess_2025");
  const fee = ann("fhvhv", "within", "cbd_fee_pt", "excess_2025");
  const speeds = ["into", "out_of", "within"].map((t) => ann("fhvhv", t, "log_mph", "excess_2025").est * 100);
  const qq = (q) => quint.find((r) => r.service === "fhvhv" && r.q === q && r.quantity === "excess_2025");
  const q1 = qq(1);
  const q5 = qq(5);
  const ci = (r, k = 100) => `${(r.ci_lo * k).toFixed(1)} to ${(r.ci_hi * k).toFixed(1)}`;
  const tiles = [
    [fmtUSD(paid.est), `more paid per Uber/Lyft trip within the CBD, on a $${fee.est.toFixed(2)} fee`,
      `Beyond the 2024 trend · 95% CI $${paid.ci_lo.toFixed(2)} to $${paid.ci_hi.toFixed(2)}`],
    [`+${d3.min(speeds).toFixed(1)} to ${d3.max(speeds).toFixed(1)}%`, "door-to-door speed of Uber/Lyft trips touching the CBD in 2025",
      "Beyond the 2024 trend; the gain had faded by 2026"],
    [`${fmtPct(q1.est * 100)} vs ${fmtPct(q5.est * 100)}`, "Uber/Lyft trips into the CBD from the poorest vs the richest fifth of neighbourhoods",
      `Beyond trend · 95% CIs ${ci(q1)} and ${ci(q5)}`],
    [`$${(summary.incidence.fees_total_usd / 1e6).toFixed(1)}M`, `CBD fees paid by taxi and Uber/Lyft riders in ${Math.round(summary.incidence.years * 12)} months`,
      `${(summary.coverage.raw_trips / 1e9).toFixed(2)} billion trips analysed, Jan 2023 – Oct 2026`],
  ];
  document.getElementById("tiles").replaceChildren(...tiles.map(([big, what, sub]) =>
    el("div", { class: "tile" }, el("div", { class: "big", text: big }), el("div", { class: "what", text: what }), el("div", { class: "ci", text: sub }))));
}

/* ---------- zone map ---------- */
const MEASURES = [
  ["pu", "Pickups (all trips)", "pickups"],
  ["pu_cbd", "Pickups going into the CBD", "pickups going into the CBD"],
  ["do", "Dropoffs (all trips)", "dropoffs"],
  ["share", "Share of pickups going into the CBD", "share of pickups going into the CBD"],
  ["income", "Median household income (ACS)", "pickups"],
];
const pad2 = (m) => String(m).padStart(2, "0");
const PERIODS = {
  2025: { year: "2025", mm: d3.range(2, 13).map(pad2), label: "2025 vs 2024", span: "Feb–Dec" },
  2026: { year: "2026", mm: d3.range(1, 11).map(pad2), label: "2026 vs 2024", span: "Jan–Oct" },
};
const MIN_BASE = { fhvhv: 1000, yellow: 4000, both: 1000 };
const mapState = { service: "fhvhv", measure: "pu", period: "2025", zone: null };

function periodIdx() {
  const P = PERIODS[mapState.period];
  return { base: P.mm.map((m) => monthIdx.get(`2024-${m}`)), post: P.mm.map((m) => monthIdx.get(`${P.year}-${m}`)) };
}
function series(service, key, zone) {
  const svcs = service === "both" ? ["fhvhv", "yellow"] : [service];
  const out = new Array(months.length).fill(0);
  let any = false;
  for (const s of svcs) {
    const a = zm.series[s]?.[key]?.[String(zone)];
    if (a) { any = true; a.forEach((v, i) => (out[i] += v)); }
  }
  return any ? out : null;
}
const sumAt = (a, idx) => idx.reduce((s, i) => s + a[i], 0);

function zoneStat(zone) {
  const z = zoneById.get(zone);
  const { measure, service } = mapState;
  if (measure === "income") return { value: z?.median_income ?? null };
  const { base, post } = periodIdx();
  if (measure === "share") {
    const pu = series(service, "pu", zone);
    if (!pu) return { value: null, b: 0, p: 0 };
    const pc = series(service, "pu_cbd", zone) || new Array(months.length).fill(0);
    const b = sumAt(pu, base);
    const p = sumAt(pu, post);
    if (b < MIN_BASE[service] || p === 0) return { value: null, b, p };
    const sb = sumAt(pc, base) / b;
    const sp = sumAt(pc, post) / p;
    return { value: (sp - sb) * 100, b, p, sb, sp };
  }
  const a = series(service, measure, zone);
  if (!a) return { value: null, b: 0, p: 0 };
  const b = sumAt(a, base);
  const p = sumAt(a, post);
  if (b < MIN_BASE[service]) return { value: null, b, p };
  return { value: (p / b - 1) * 100, b, p };
}

function divergingColors() {
  return darkMode.matches
    ? ["#ff8f8f", "#c94a4b", "#6b3232", "#383838", "#24466f", "#2f7fd6", "#8cc0f5"]
    : ["#a42a2b", "#ec4647", "#f6b0b0", "#efefef", "#a9cdf6", "#257de0", "#174f9c"];
}
function sequentialColors() {
  return darkMode.matches
    ? ["#16263b", "#183f70", "#1b5aaa", "#2f7fd6", "#5fa3ec", "#93c3f4", "#cce3fd"]
    : ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"];
}

function colorScale(stats) {
  if (mapState.measure === "income") {
    const vals = [...stats.values()].map((s) => s.value).filter((v) => v != null);
    const s = d3.scaleQuantile().domain(vals).range(sequentialColors());
    s.kind = "quantile";
    return s;
  }
  const lim = mapState.measure === "share" ? 10 : 30;
  const s = d3.scaleLinear().domain(d3.range(-3, 4).map((k) => (k * lim) / 3)).range(divergingColors())
    .interpolate(d3.interpolateLab).clamp(true);
  s.kind = "diverging";
  s.lim = lim;
  return s;
}

const MAP_W = 620;
const MAP_H = 640;
const mapSvg = d3.select("#map").append("svg").attr("viewBox", `0 0 ${MAP_W} ${MAP_H}`);
const proj = d3.geoMercator().fitExtent([[6, 6], [MAP_W - 6, MAP_H - 6]], geo);
const geoPath = d3.geoPath(proj);
const pattern = mapSvg.append("defs").append("pattern").attr("id", "nodata").attr("patternUnits", "userSpaceOnUse")
  .attr("width", 6).attr("height", 6).attr("patternTransform", "rotate(45)");
pattern.append("rect").attr("width", 6).attr("height", 6).style("fill", "var(--nodata)");
pattern.append("line").attr("x1", 0).attr("y1", 0).attr("x2", 0).attr("y2", 6).style("stroke", "var(--hatch)").attr("stroke-width", 1.4);
const zonePaths = mapSvg.append("g").selectAll("path").data(geo.features).join("path")
  .attr("class", "zone").attr("d", geoPath)
  .on("pointermove", (e, f) => showTip(e, zoneTip(f.properties.zone)))
  .on("pointerleave", hideTip)
  .on("click", (e, f) => selectZone(f.properties.zone));
const cbdOutline = mapSvg.append("path").datum(cbdGeo).attr("class", "cbd").attr("d", geoPath);

function zoneTip(zone) {
  const z = zoneById.get(zone);
  const s = zoneStat(zone);
  const nodes = [tipTitle(z ? z.zone_name : `Zone ${zone}`), tipSub(z ? `${z.borough} · ${CLASS[z.class]}` : "")];
  const P = PERIODS[mapState.period];
  if (mapState.measure === "income") {
    nodes.push(tipRow(s.value != null ? `$${fmtInt(s.value)}` : "No data", "median household income"));
  } else if (s.value == null) {
    nodes.push(tipSub(`Too few ${SVC[mapState.service]} trips to compare`));
  } else if (mapState.measure === "share") {
    nodes.push(tipRow(fmtPP(s.value), `${P.label} (${P.span})`));
    nodes.push(tipSub(`${(s.sb * 100).toFixed(1)}% → ${(s.sp * 100).toFixed(1)}% of pickups`));
  } else {
    nodes.push(tipRow(fmtPct(s.value), `${P.label} (${P.span})`));
    nodes.push(tipSub(`${fmtInt(s.b)} → ${fmtInt(s.p)} ${MEASURES.find((m) => m[0] === mapState.measure)[2]}`));
  }
  return nodes;
}

function drawLegend(scale) {
  const root = document.getElementById("map-legend");
  root.replaceChildren();
  const W = 260;
  const svg = d3.select(root).append("svg").attr("width", W).attr("height", 34);
  if (scale.kind === "diverging") {
    const id = "lg-div";
    const grad = svg.append("defs").append("linearGradient").attr("id", id);
    d3.range(0, 1.0001, 0.05).forEach((t) => grad.append("stop").attr("offset", t).attr("stop-color", scale(-scale.lim + 2 * scale.lim * t)));
    svg.append("rect").attr("x", 0).attr("y", 2).attr("width", W).attr("height", 10).attr("rx", 3).attr("fill", `url(#${id})`);
    const x = d3.scaleLinear().domain([-scale.lim, scale.lim]).range([0, W]);
    const f = mapState.measure === "share" ? (v) => `${sign(v)}${Math.abs(v)} pts` : (v) => `${sign(v)}${Math.abs(v)}%`;
    [-scale.lim, -scale.lim / 2, 0, scale.lim / 2, scale.lim].forEach((v, i, a) => {
      const label = i === 0 ? `≤ ${f(v)}` : i === a.length - 1 ? `≥ ${f(v)}` : f(v);
      svg.append("text").attr("x", x(v)).attr("y", 27).attr("text-anchor", i === 0 ? "start" : i === a.length - 1 ? "end" : "middle").text(label);
    });
  } else {
    const colors = scale.range();
    const q = scale.quantiles();
    const bw = W / colors.length;
    colors.forEach((c, i) => svg.append("rect").attr("x", i * bw).attr("y", 2).attr("width", bw - 2).attr("height", 10).attr("rx", 2).attr("fill", c));
    q.forEach((v, i) => { if (i % 2 === 0) svg.append("text").attr("x", (i + 1) * bw).attr("y", 27).attr("text-anchor", "middle").text(`$${Math.round(v / 1000)}k`); });
  }
  root.append(
    el("span", {}, el("span", { class: "swatch", style: "background: repeating-linear-gradient(45deg, var(--hatch) 0 1.5px, var(--nodata) 1.5px 4px)" }), "Too few trips / no data"),
    el("span", {}, el("span", { class: "swatch", style: "background: transparent; border: 1.5px solid var(--ink)" }), "CBD (MTA geofence)"),
  );
}

let currentStats = new Map();
function recolor() {
  currentStats = new Map(geo.features.map((f) => [f.properties.zone, zoneStat(f.properties.zone)]));
  const scale = colorScale(currentStats);
  zonePaths.style("fill", (f) => {
    const v = currentStats.get(f.properties.zone).value;
    return v == null ? "url(#nodata)" : scale(v);
  });
  drawLegend(scale);
  renderZoneTable();
  document.getElementById("yellow-note").hidden = mapState.service === "fhvhv" || mapState.measure === "income";
  if (mapState.zone != null) renderDetail();
}

function selectZone(zone) {
  mapState.zone = zone;
  zonePaths.classed("sel", (f) => f.properties.zone === zone);
  zonePaths.filter((f) => f.properties.zone === zone).raise();
  cbdOutline.raise();
  renderDetail();
}

function quintileLabel(q) {
  if (q == null) return "Not ranked (CBD, boundary, or under 1,500 residents)";
  return `Q${q}${q === 1 ? " (poorest fifth)" : q === 5 ? " (richest fifth)" : ""}`;
}

function renderDetail() {
  const zone = mapState.zone;
  const z = zoneById.get(zone);
  const root = document.getElementById("detail");
  if (!z) { root.replaceChildren(el("p", { class: "empty", text: `Zone ${zone} has no reference data.` })); return; }
  const s = currentStats.get(zone) || zoneStat(zone);
  const P = PERIODS[mapState.period];
  const mLabel = MEASURES.find((m) => m[0] === mapState.measure);
  let valueText = "—";
  if (mapState.measure === "income") valueText = z.median_income != null ? `$${fmtInt(z.median_income)}` : "No data";
  else if (s.value != null) valueText = mapState.measure === "share" ? fmtPP(s.value) : fmtPct(s.value);
  else valueText = "Too few trips";
  const dl = el("dl", {},
    el("dt", { text: mapState.measure === "income" ? "Median income" : `${mLabel[1]}, ${P.label}` }), el("dd", { text: valueText }),
    el("dt", { text: "Residents" }), el("dd", { text: z.population ? fmtInt(z.population) : "—" }),
    el("dt", { text: "Median household income" }), el("dd", { text: z.median_income ? `$${fmtInt(z.median_income)}` : "—" }),
    el("dt", { text: "Income group" }), el("dd", { text: quintileLabel(z.income_quintile) }),
    el("dt", { text: "Households without a car" }), el("dd", { text: z.share_no_vehicle != null ? `${(z.share_no_vehicle * 100).toFixed(0)}%` : "—" }),
  );
  const key = mapState.measure === "income" ? "pu" : mapState.measure;
  const chartTitle = key === "share" ? "Share of pickups going into the CBD, by month" : `Monthly ${mLabel[2]}`;
  const chart = el("div");
  const svcs = mapState.service === "both" ? ["fhvhv", "yellow"] : [mapState.service];
  const colors = { fhvhv: "var(--series-1)", yellow: "var(--series-2)" };
  const lines = svcs.map((svc) => {
    let values;
    if (key === "share") {
      const pu = series(svc, "pu", zone);
      const pc = series(svc, "pu_cbd", zone);
      values = pu ? pu.map((v, i) => (v > 0 ? (100 * (pc ? pc[i] : 0)) / v : null)) : months.map(() => null);
    } else {
      const a = series(svc, key, zone);
      values = a || months.map(() => 0);
    }
    return { name: SVC[svc], color: colors[svc], values };
  });
  const legend = svcs.length > 1
    ? el("div", { class: "legend" }, ...lines.map((l) => el("span", {}, el("span", { class: "swatch", style: `height:2px;width:14px;vertical-align:4px;background:${l.color}` }), l.name)))
    : null;
  root.replaceChildren(
    el("h3", { text: z.zone_name }),
    el("div", { class: "meta", text: `${z.borough} · ${CLASS[z.class]} · zone ${zone}` }),
    dl,
    el("div", { class: "note", style: "margin:0 0 2px;color:var(--ink)", text: `${chartTitle}${svcs.length === 1 ? ` · ${SVC[svcs[0]]}` : ""}` }),
    chart, ...(legend ? [legend] : []),
  );
  lineChart(chart, lines, key === "share" ? (v) => `${v.toFixed(0)}%` : fmtSI, key === "share" ? (v) => `${v.toFixed(1)}%` : fmtInt);
}

function lineChart(node, lines, yTick, yTip) {
  const W = 460;
  const H = 230;
  const m = { t: 24, r: 12, b: 24, l: 46 };
  const svg = d3.select(node).append("svg").attr("viewBox", `0 0 ${W} ${H}`).style("width", "100%").style("height", "auto");
  const x = d3.scaleTime().domain(d3.extent(monthDates)).range([m.l, W - m.r]);
  const ymax = d3.max(lines.flatMap((l) => l.values.filter((v) => v != null))) || 1;
  const y = d3.scaleLinear().domain([0, ymax]).nice().range([H - m.b, m.t]);
  svg.append("g").attr("class", "gridline").attr("transform", `translate(${m.l},0)`)
    .call(d3.axisLeft(y).ticks(5).tickSize(-(W - m.l - m.r)).tickFormat(yTick)).call((g) => g.select(".domain").remove());
  svg.append("g").attr("class", "axis").attr("transform", `translate(0,${H - m.b})`)
    .call(d3.axisBottom(x).ticks(d3.timeYear.every(1)).tickFormat(d3.timeFormat("%Y")));
  const px = x(POLICY);
  svg.append("line").attr("class", "policy").attr("x1", px).attr("x2", px).attr("y1", m.t).attr("y2", H - m.b);
  svg.append("text").attr("x", px).attr("y", m.t - 8).attr("text-anchor", "middle").text("Fee starts 5 Jan 2025");
  const line = d3.line().defined((d) => d[1] != null).x((d) => x(d[0])).y((d) => y(d[1]));
  for (const l of lines) {
    svg.append("path").attr("fill", "none").style("stroke", l.color).attr("stroke-width", 2)
      .attr("stroke-linejoin", "round").attr("stroke-linecap", "round")
      .attr("d", line(monthDates.map((d, i) => [d, l.values[i]])));
  }
  const cross = svg.append("line").attr("class", "crosshair").attr("y1", m.t).attr("y2", H - m.b).style("display", "none");
  const dots = lines.map((l) => svg.append("circle").attr("r", 4).style("fill", l.color).style("stroke", "var(--surface)").attr("stroke-width", 2).style("display", "none"));
  svg.append("rect").attr("x", m.l).attr("y", m.t).attr("width", W - m.l - m.r).attr("height", H - m.t - m.b).attr("fill", "transparent")
    .on("pointermove", (e) => {
      const [mx] = d3.pointer(e);
      const i = d3.bisectCenter(monthDates, x.invert(mx));
      const cx = x(monthDates[i]);
      cross.attr("x1", cx).attr("x2", cx).style("display", null);
      lines.forEach((l, k) => {
        const v = l.values[i];
        dots[k].style("display", v == null ? "none" : null).attr("cx", cx).attr("cy", v == null ? 0 : y(v));
      });
      showTip(e, [tipTitle(fmtMonth(monthDates[i])), ...lines.map((l) => tipRow(l.values[i] == null ? "—" : yTip(l.values[i]), l.name, l.color))]);
    })
    .on("pointerleave", () => { cross.style("display", "none"); dots.forEach((d) => d.style("display", "none")); hideTip(); });
}

/* zone table (the map's table view) */
let tableSort = { key: "value", dir: -1 };
function renderZoneTable() {
  const table = document.getElementById("zone-table");
  const income = mapState.measure === "income";
  const cols = income
    ? [["zone_name", "Zone"], ["borough", "Borough"], ["class", "Class"], ["value", "Median income", true]]
    : [["zone_name", "Zone"], ["borough", "Borough"], ["class", "Class"], ["b", "2024 trips", true], ["p", `${PERIODS[mapState.period].year} trips`, true], ["value", mapState.measure === "share" ? "Change (pts)" : "Change", true]];
  const rows = geo.features.map((f) => {
    const z = zoneById.get(f.properties.zone) || {};
    return { zone: f.properties.zone, zone_name: z.zone_name, borough: z.borough, class: z.class, ...currentStats.get(f.properties.zone) };
  });
  rows.sort((a, b) => {
    const va = a[tableSort.key];
    const vb = b[tableSort.key];
    if (va == null) return 1;
    if (vb == null) return -1;
    return (va > vb ? 1 : va < vb ? -1 : 0) * tableSort.dir;
  });
  const fmt = (k, v) => {
    if (v == null) return "—";
    if (k === "value") return income ? `$${fmtInt(v)}` : mapState.measure === "share" ? fmtPP(v) : fmtPct(v);
    if (k === "b" || k === "p") return fmtInt(v);
    if (k === "class") return { cbd: "CBD", boundary: "Boundary", outside: "Outside" }[v];
    return v;
  };
  const head = el("tr", {}, ...cols.map(([k, label, num]) => {
    const th = el("th", { class: num ? "num" : null, "data-sort": k, text: label + (tableSort.key === k ? (tableSort.dir > 0 ? " ▲" : " ▼") : "") });
    th.addEventListener("click", () => { tableSort = { key: k, dir: tableSort.key === k ? -tableSort.dir : num ? -1 : 1 }; renderZoneTable(); });
    return th;
  }));
  const body = rows.map((r) => {
    const tr = el("tr", { style: "cursor:pointer" }, ...cols.map(([k, , num]) => el("td", { class: num ? "num" : null, text: fmt(k, r[k]) })));
    tr.addEventListener("click", () => { selectZone(r.zone); document.getElementById("map-section").scrollIntoView({ behavior: "smooth" }); });
    return tr;
  });
  table.replaceChildren(el("thead", {}, head), el("tbody", {}, ...body));
}

function setupMap() {
  seg("c-service", [["fhvhv", "Uber/Lyft"], ["yellow", "Yellow taxi"], ["both", "Both"]], mapState.service, (v) => { mapState.service = v; recolor(); });
  const sel = document.getElementById("c-measure");
  sel.replaceChildren(...MEASURES.map(([v, label]) => el("option", { value: v, text: label })));
  sel.addEventListener("change", () => { mapState.measure = sel.value; recolor(); });
  seg("c-period", Object.entries(PERIODS).map(([k, p]) => [k, `${p.label} (${p.span})`]), mapState.period, (v) => { mapState.period = v; recolor(); });
  const names = zones.filter((z) => z.zone_name).map((z) => [`${z.zone_name} (${z.borough})`, z.zone]);
  document.getElementById("zone-names").replaceChildren(...names.map(([n]) => el("option", { value: n })));
  const find = document.getElementById("c-find");
  find.addEventListener("change", () => {
    const hit = names.find(([n]) => n.toLowerCase() === find.value.toLowerCase())
      || names.find(([n]) => n.toLowerCase().includes(find.value.toLowerCase()));
    if (hit) selectZone(hit[1]);
  });
  recolor();
}

/* ---------- event studies ---------- */
const OUTCOMES = {
  trips: { label: "Trips", unit: "pct" },
  log_mph: { label: "Door-to-door speed", unit: "pct" },
  rider_total_pt: { label: "Rider price per trip", unit: "usd" },
  driver_pay_pt: { label: "Driver pay per trip", unit: "usd" },
};
const evState = { service: "fhvhv", outcome: "trips" };
let evSeg;
function setupEvents() {
  seg("e-service", [["fhvhv", "Uber/Lyft"], ["yellow", "Yellow taxi"]], evState.service, (v) => {
    evState.service = v;
    evSeg.disable("driver_pay_pt", v === "yellow");
    if (v === "yellow" && evState.outcome === "driver_pay_pt") { evState.outcome = "trips"; evSeg.set("trips"); }
    renderEvents();
  });
  evSeg = seg("e-outcome", Object.entries(OUTCOMES).map(([k, o]) => [k, o.label]), evState.outcome, (v) => { evState.outcome = v; renderEvents(); });
  renderEvents();
}

function renderEvents() {
  const { service, outcome } = evState;
  const unit = OUTCOMES[outcome].unit;
  const k = unit === "pct" ? 100 : 1;
  const rows = evRows.filter((r) => r.service === service && r.outcome === outcome);
  const grid = document.getElementById("ev-grid");
  grid.replaceChildren();
  const lo = d3.min(rows, (r) => r.ci_lo * k);
  const hi = d3.max(rows, (r) => r.ci_hi * k);
  const W = 360;
  const H = 230;
  const m = { t: 26, r: 10, b: 24, l: 44 };
  const x = d3.scaleTime().domain([new Date(2023, 0, 1), new Date(2026, 10, 1)]).range([m.l, W - m.r]);
  const y = d3.scaleLinear().domain([Math.min(0, lo), Math.max(0, hi)]).nice().range([H - m.b, m.t]);
  const fmtV = unit === "pct" ? (v) => fmtPct(v) : (v) => fmtUSD(v);
  const tick = unit === "pct" ? (v) => `${v}%` : (v) => `$${v}`;
  for (const t of ["into", "out_of", "within"]) {
    const data = rows.filter((r) => r.ttype === t).map((r) => ({ ...r, d: monthDate(r.month) })).sort((a, b) => a.d - b.d);
    const node = el("div");
    grid.append(node);
    const svg = d3.select(node).append("svg").attr("viewBox", `0 0 ${W} ${H}`).style("width", "100%").style("height", "auto")
      .attr("role", "img").attr("aria-label", `${TTYPE[t]}: ${OUTCOMES[outcome].label}`);
    svg.append("text").attr("class", "panel-title").attr("x", m.l).attr("y", 14).text(TTYPE[t]);
    svg.append("rect").attr("x", x(new Date(2024, 0, 1))).attr("width", x(new Date(2025, 0, 1)) - x(new Date(2024, 0, 1)))
      .attr("y", m.t).attr("height", H - m.t - m.b).style("fill", "var(--band)");
    svg.append("text").attr("x", x(new Date(2024, 6, 1))).attr("y", m.t + 12).attr("text-anchor", "middle").text("baseline");
    svg.append("g").attr("class", "gridline").attr("transform", `translate(${m.l},0)`)
      .call(d3.axisLeft(y).ticks(5).tickSize(-(W - m.l - m.r)).tickFormat(tick)).call((g) => g.select(".domain").remove());
    svg.append("g").attr("class", "axis").attr("transform", `translate(0,${H - m.b})`)
      .call(d3.axisBottom(x).ticks(d3.timeYear.every(1)).tickFormat(d3.timeFormat("%Y")));
    svg.append("line").attr("class", "zero").attr("x1", m.l).attr("x2", W - m.r).attr("y1", y(0)).attr("y2", y(0));
    const px = x(POLICY);
    svg.append("line").attr("class", "policy").attr("x1", px).attr("x2", px).attr("y1", m.t).attr("y2", H - m.b);
    if (!data.length) {
      svg.append("text").attr("x", W / 2).attr("y", H / 2).attr("text-anchor", "middle").text("Not available for this service");
      continue;
    }
    const segs = [data.filter((r) => r.month < "2024"), data.filter((r) => r.month >= "2025")];
    const area = d3.area().x((r) => x(r.d)).y0((r) => y(r.ci_lo * k)).y1((r) => y(r.ci_hi * k));
    const line = d3.line().x((r) => x(r.d)).y((r) => y(r.coef * k));
    for (const s of segs) {
      if (!s.length) continue;
      svg.append("path").attr("d", area(s)).style("fill", "var(--series-1)").attr("opacity", 0.14);
      svg.append("path").attr("d", line(s)).attr("fill", "none").style("stroke", "var(--series-1)").attr("stroke-width", 2)
        .attr("stroke-linejoin", "round").attr("stroke-linecap", "round");
    }
    const cross = svg.append("line").attr("class", "crosshair").attr("y1", m.t).attr("y2", H - m.b).style("display", "none");
    const dot = svg.append("circle").attr("r", 4).style("fill", "var(--series-1)").style("stroke", "var(--surface)").attr("stroke-width", 2).style("display", "none");
    svg.append("rect").attr("x", m.l).attr("y", m.t).attr("width", W - m.l - m.r).attr("height", H - m.t - m.b).attr("fill", "transparent")
      .on("pointermove", (e) => {
        const [mx] = d3.pointer(e);
        const i = d3.bisectCenter(data.map((r) => r.d), x.invert(mx));
        const r = data[i];
        cross.attr("x1", x(r.d)).attr("x2", x(r.d)).style("display", null);
        dot.attr("cx", x(r.d)).attr("cy", y(r.coef * k)).style("display", null);
        showTip(e, [tipTitle(`${TTYPE[t]} · ${fmtMonth(r.d)}`), tipRow(fmtV(r.coef * k), "vs same month of 2024", "var(--series-1)"),
          tipSub(`95% CI ${fmtV(r.ci_lo * k)} to ${fmtV(r.ci_hi * k)}`)]);
      })
      .on("pointerleave", () => { cross.style("display", "none"); dot.style("display", "none"); hideTip(); });
  }
}

/* ---------- findings table ---------- */
const FINDINGS = [
  ["trips", "Trips", "pct"],
  ["log_mph", "Door-to-door speed", "pct"],
  ["cbd_fee_pt", "CBD fee charged per trip", "fee"],
  ["rider_total_pt", "What the rider pays per trip (excl. tips)", "usd"],
  ["fare_pt", "Base fare per trip", "usd"],
  ["driver_pay_pt", "Driver pay per trip", "usd"],
  ["wait_min", "Wait for pickup (minutes)", "min"],
];
const QUANT = [["excess_2025", "Beyond trend, 2025"], ["y2025", "2025 vs 2024"], ["y2025q1", "Jan–Mar 2025 vs 2024"], ["y2026", "2026 vs 2024"], ["pre_change", "2024 vs 2023 (pre-trend)"]];
const fState = { service: "fhvhv", quantity: "excess_2025" };
function renderFindings() {
  const table = document.getElementById("findings-table");
  const cols = ["into", "out_of", "within"];
  const fmtV = (unit, v) => (unit === "pct" ? fmtPct(v * 100) : unit === "min" ? `${sign(+v.toFixed(2))}${Math.abs(v).toFixed(2)}` : unit === "fee" ? `$${v.toFixed(2)}` : fmtUSD(v));
  const body = FINDINGS.map(([o, label, unit]) => el("tr", {}, el("td", { text: label }), ...cols.map((t) => {
    const r = annual.find((a) => a.service === fState.service && a.ttype === t && a.outcome === o && a.quantity === fState.quantity);
    if (!r || r.est == null) return el("td", { class: "num", text: "—" });
    if (unit === "fee") return el("td", { class: "num", text: fmtV(unit, r.est) });
    const crosses = r.ci_lo <= 0 && r.ci_hi >= 0;
    return el("td", { class: "num", style: crosses ? "color:var(--ink-2)" : null },
      el("b", { text: fmtV(unit, r.est) }), el("br"),
      el("span", { style: "color:var(--ink-2);font-size:12px", text: `[${fmtV(unit, r.ci_lo)}, ${fmtV(unit, r.ci_hi)}]` }));
  })));
  table.replaceChildren(
    el("thead", {}, el("tr", {}, el("th", { text: `${SVC[fState.service]}, ${QUANT.find((q) => q[0] === fState.quantity)[1]}` }), ...cols.map((t) => el("th", { class: "num", text: TTYPE[t] })))),
    el("tbody", {}, ...body),
  );
}
function setupFindings() {
  seg("f-service", [["fhvhv", "Uber/Lyft"], ["yellow", "Yellow taxi"]], fState.service, (v) => { fState.service = v; renderFindings(); });
  seg("f-quantity", QUANT, fState.quantity, (v) => { fState.quantity = v; renderFindings(); });
  renderFindings();
  const note = el("p", { class: "note", text: "Point estimate with 95% confidence interval. Grey cells: the interval includes zero. Yellow cabs have no driver-pay or wait-time data." });
  document.getElementById("findings").append(note);
}

/* ---------- income charts ---------- */
const QQ = [["excess_2025", "Beyond trend, 2025"], ["y2025", "2025 vs 2024"], ["y2026", "2026 vs 2024"], ["pre_change", "2024 vs 2023"]];
let qQuantity = "excess_2025";
const QLAB = ["Q1 poorest", "Q2", "Q3", "Q4", "Q5 richest"];
function renderQuintile() {
  const rows = quint.filter((r) => r.service === "fhvhv" && r.quantity === qQuantity).sort((a, b) => a.q - b.q);
  const node = document.getElementById("quintile-chart");
  node.replaceChildren();
  const W = 460;
  const H = 250;
  const m = { t: 16, r: 12, b: 28, l: 46 };
  const x = d3.scaleBand().domain(rows.map((r) => r.q)).range([m.l, W - m.r]).padding(0.4);
  const y = d3.scaleLinear().domain([Math.min(0, d3.min(rows, (r) => r.ci_lo * 100)), Math.max(0, d3.max(rows, (r) => r.ci_hi * 100))]).nice().range([H - m.b, m.t]);
  const svg = d3.select(node).append("svg").attr("viewBox", `0 0 ${W} ${H}`).style("width", "100%").style("height", "auto");
  svg.append("g").attr("class", "gridline").attr("transform", `translate(${m.l},0)`)
    .call(d3.axisLeft(y).ticks(5).tickSize(-(W - m.l - m.r)).tickFormat((v) => `${v}%`)).call((g) => g.select(".domain").remove());
  svg.append("g").attr("class", "axis").attr("transform", `translate(0,${H - m.b})`).call(d3.axisBottom(x).tickFormat((q) => QLAB[q - 1]));
  svg.append("line").attr("class", "zero").attr("x1", m.l).attr("x2", W - m.r).attr("y1", y(0)).attr("y2", y(0));
  const g = svg.selectAll("g.q").data(rows).join("g").attr("class", "q").attr("transform", (r) => `translate(${x(r.q) + x.bandwidth() / 2},0)`);
  g.append("line").attr("y1", (r) => y(r.ci_lo * 100)).attr("y2", (r) => y(r.ci_hi * 100)).style("stroke", "var(--series-1)").attr("stroke-width", 2).attr("stroke-linecap", "round");
  g.append("circle").attr("cy", (r) => y(r.est * 100)).attr("r", 5).style("fill", "var(--series-1)").style("stroke", "var(--surface)").attr("stroke-width", 2);
  g.filter((r) => r.q === 1 || r.q === 5).append("text").attr("class", "direct").attr("x", 10).attr("y", (r) => y(r.est * 100) + 4).text((r) => fmtPct(r.est * 100));
  g.append("rect").attr("x", -x.step() / 2).attr("width", x.step()).attr("y", m.t).attr("height", H - m.t - m.b).attr("fill", "transparent")
    .on("pointermove", (e, r) => showTip(e, [tipTitle(`${QLAB[r.q - 1]} fifth of neighbourhoods`), tipRow(fmtPct(r.est * 100), QQ.find((q) => q[0] === qQuantity)[1], "var(--series-1)"),
      tipSub(`95% CI ${fmtPct(r.ci_lo * 100)} to ${fmtPct(r.ci_hi * 100)}`)]))
    .on("pointerleave", hideTip);
}
function renderIncidence() {
  const rows = incidence.filter((r) => /^Q\d$/.test(r.group));
  const node = document.getElementById("incidence-chart");
  node.replaceChildren();
  const W = 460;
  const H = 250;
  const m = { t: 16, r: 12, b: 28, l: 46 };
  const x = d3.scaleBand().domain(rows.map((r) => r.group)).range([m.l, W - m.r]).padding(0.3);
  const y = d3.scaleLinear().domain([0, d3.max(rows, (r) => r.fees_per_resident_year)]).nice().range([H - m.b, m.t]);
  const svg = d3.select(node).append("svg").attr("viewBox", `0 0 ${W} ${H}`).style("width", "100%").style("height", "auto");
  svg.append("g").attr("class", "gridline").attr("transform", `translate(${m.l},0)`)
    .call(d3.axisLeft(y).ticks(5).tickSize(-(W - m.l - m.r)).tickFormat((v) => `$${v}`)).call((g) => g.select(".domain").remove());
  svg.append("g").attr("class", "axis").attr("transform", `translate(0,${H - m.b})`).call(d3.axisBottom(x).tickFormat((gname) => QLAB[+gname.slice(1) - 1]));
  const bw = Math.min(24, x.bandwidth());
  const bar = (r) => {
    const x0 = x(r.group) + (x.bandwidth() - bw) / 2;
    const y0 = y(r.fees_per_resident_year);
    const yb = y(0);
    const rr = Math.min(4, (yb - y0) / 2);
    return `M${x0},${yb}V${y0 + rr}Q${x0},${y0} ${x0 + rr},${y0}H${x0 + bw - rr}Q${x0 + bw},${y0} ${x0 + bw},${y0 + rr}V${yb}Z`;
  };
  svg.selectAll("path.bar").data(rows).join("path").attr("class", "bar").attr("d", bar).style("fill", "var(--series-1)");
  svg.selectAll("text.direct").data(rows.filter((r) => r.group === "Q1" || r.group === "Q5")).join("text").attr("class", "direct")
    .attr("x", (r) => x(r.group) + x.bandwidth() / 2).attr("y", (r) => y(r.fees_per_resident_year) - 6).attr("text-anchor", "middle")
    .text((r) => `$${r.fees_per_resident_year.toFixed(2)}`);
  svg.selectAll("rect.hit").data(rows).join("rect").attr("class", "hit").attr("x", (r) => x(r.group) - (x.step() - x.bandwidth()) / 2)
    .attr("width", x.step()).attr("y", m.t).attr("height", H - m.t - m.b).attr("fill", "transparent")
    .on("pointermove", (e, r) => showTip(e, [tipTitle(`${QLAB[+r.group.slice(1) - 1]} fifth of neighbourhoods`),
      tipRow(`$${r.fees_per_resident_year.toFixed(2)}`, "per resident per year", "var(--series-1)"),
      tipRow(`$${r.fees_per_household_year.toFixed(2)}`, "per household per year"),
      tipSub(`${r.fees_pct_of_median_income.toFixed(3)}% of median household income · ${r.trips_per_resident_year.toFixed(1)} trips per resident per year`)]))
    .on("pointerleave", hideTip);
}
function setupIncome() {
  seg("q-quantity", QQ, qQuantity, (v) => { qQuantity = v; renderQuintile(); });
  renderQuintile();
  renderIncidence();
}

/* ---------- SQL playground ---------- */
const METRIC_DOC = {
  trips: "number of trips",
  miles: "total trip miles",
  secs: "total trip duration in seconds",
  fare: "total base fare, USD (before fees and tips)",
  rider_total: "total paid by riders, USD, excl. tips (fare + tolls, taxes, surcharges, CBD fee)",
  driver_pay: "total paid to drivers, USD, excl. tips (Uber/Lyft only)",
  cbd_fee: "total CBD fee charged, USD (0 before 2025-01-05)",
  tips: "total tips, USD (yellow: card tips only)",
  trips_charged: "trips that paid the CBD fee",
  wait_secs: "total seconds from request to pickup (Uber/Lyft only)",
  trips_with_wait: "trips with a known wait time",
};
const SCHEMA = {
  zones: ["One row per taxi zone (1–263) with its CBD class and ACS 2020–2024 data", {
    zone: "taxi zone id", borough: "borough", zone_name: "zone name", class: "'cbd', 'boundary' or 'outside'",
    population: "residents", households: "households", median_income: "median household income, USD",
    income_quintile: "1 (poorest fifth outside the CBD) to 5 (richest); NULL for CBD/boundary/small zones",
    share_no_vehicle: "share of households with no car",
  }],
  zone_month: ["Trips per month by pickup zone and the class of the dropoff zone", {
    service: "'fhvhv' (Uber/Lyft) or 'yellow'", month: "'YYYY-MM'", pu_zone: "pickup zone", do_class: "dropoff zone class", "…": "metrics below",
  }],
  zone_month_do: ["Trips per month by dropoff zone and the class of the pickup zone", {
    service: "'fhvhv' or 'yellow'", month: "'YYYY-MM'", do_zone: "dropoff zone", pu_class: "pickup zone class", "…": "metrics below",
  }],
  class_day: ["Trips per day by company and the classes of both ends", {
    service: "'fhvhv' or 'yellow'", company: "'uber', 'lyft' or 'yellow'", date: "pickup date (DATE)", pu_class: "pickup class", do_class: "dropoff class", "…": "metrics below",
  }],
  class_month_hour: ["Trips per month and pickup hour, weekday vs weekend", {
    service: "'fhvhv' or 'yellow'", company: "'uber', 'lyft' or 'yellow'", month: "'YYYY-MM'", day_type: "'weekday' or 'weekend'",
    hour: "pickup hour 0–23", pu_class: "pickup class", do_class: "dropoff class", "…": "metrics below",
  }],
};
const EXAMPLES = [
  ["Trips by year and service", "SELECT left(month, 4) AS year, service,\n       round(sum(trips) / 1e6, 1) AS million_trips\nFROM zone_month\nGROUP BY ALL\nORDER BY year, service;"],
  ["Top zones sending Uber/Lyft riders into the CBD, 2025", "SELECT z.zone_name, z.borough, sum(m.trips) AS trips_into_cbd\nFROM zone_month m\nJOIN zones z ON z.zone = m.pu_zone\nWHERE m.service = 'fhvhv' AND m.do_class = 'cbd'\n  AND z.class = 'outside' AND m.month LIKE '2025-%'\nGROUP BY ALL\nORDER BY trips_into_cbd DESC\nLIMIT 10;"],
  ["CBD fees collected per month", "SELECT month, service,\n       round(sum(cbd_fee) / 1e6, 2) AS fees_million_usd,\n       round(sum(trips_charged) / sum(trips), 3) AS share_charged\nFROM class_month_hour\nWHERE month >= '2025-01'\nGROUP BY ALL\nORDER BY month, service;"],
  ["Uber/Lyft speed into the CBD by year", "SELECT left(month, 4) AS year,\n       round(sum(miles) / (sum(secs) / 3600), 2) AS mph\nFROM class_month_hour\nWHERE service = 'fhvhv' AND pu_class = 'outside' AND do_class = 'cbd'\nGROUP BY year\nORDER BY year;"],
  ["Uber vs Lyft market share", "SELECT year, company, trips,\n       round(100 * trips / sum(trips) OVER (PARTITION BY year), 1) AS pct\nFROM (\n  SELECT year(date) AS year, company, sum(trips) AS trips\n  FROM class_day\n  WHERE service = 'fhvhv'\n  GROUP BY ALL\n)\nORDER BY year, company;"],
  ["Busiest days of 2024", "SELECT date, strftime(date, '%A') AS weekday, sum(trips) AS trips\nFROM class_day\nWHERE year(date) = 2024\nGROUP BY ALL\nORDER BY trips DESC\nLIMIT 10;"],
];
const TABLES = Object.keys(SCHEMA);
let connPromise = null;
const sqlBox = document.getElementById("sql");
const runBtn = document.getElementById("run");
const statusEl = document.getElementById("sql-status");
const errEl = document.getElementById("sql-error");

function getConn() {
  if (!connPromise) {
    connPromise = (async () => {
      statusEl.textContent = "Downloading DuckDB-WASM…";
      const duckdb = await import("https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@1.29.0/+esm");
      const bundle = await duckdb.selectBundle(duckdb.getJsDelivrBundles());
      const workerUrl = URL.createObjectURL(new Blob([`importScripts("${bundle.mainWorker}");`], { type: "text/javascript" }));
      const worker = new Worker(workerUrl);
      const db = new duckdb.AsyncDuckDB(new duckdb.VoidLogger(), worker);
      await db.instantiate(bundle.mainModule, bundle.pthreadWorker);
      URL.revokeObjectURL(workerUrl);
      const conn = await db.connect();
      for (const t of TABLES) {
        await db.registerFileURL(`${t}.parquet`, new URL(`${D}${t}.parquet`, location.href).href, duckdb.DuckDBDataProtocol.HTTP, false);
        await conn.query(`CREATE VIEW ${t} AS SELECT * FROM read_parquet('${t}.parquet')`);
      }
      return conn;
    })().catch((e) => { connPromise = null; throw e; });
  }
  return connPromise;
}

function cellText(v, type) {
  if (v == null) return "NULL";
  const ts = String(type);
  if (ts.startsWith("Date")) return new Date(Number(v)).toISOString().slice(0, 10);
  if (ts.startsWith("Timestamp")) return new Date(Number(v)).toISOString().replace("T", " ").slice(0, 19);
  if (typeof v === "bigint") return v > -10000n && v < 10000n ? String(v) : v.toLocaleString("en-US");
  if (typeof v === "number") return Number.isInteger(v) ? (Math.abs(v) < 10000 ? String(v) : v.toLocaleString("en-US")) : (Math.abs(v) >= 1000 ? v.toLocaleString("en-US", { maximumFractionDigits: 2 }) : String(+v.toPrecision(6)));
  return String(v);
}

async function runSQL() {
  const q = sqlBox.value.trim();
  if (!q) return;
  runBtn.disabled = true;
  errEl.hidden = true;
  try {
    const conn = await getConn();
    statusEl.textContent = "Running…";
    const t0 = performance.now();
    const res = await conn.query(q);
    const ms = performance.now() - t0;
    const fields = res.schema.fields;
    const rows = res.toArray();
    const shown = rows.slice(0, 500);
    const table = document.getElementById("sql-result");
    table.replaceChildren(
      el("thead", {}, el("tr", {}, ...fields.map((f) => el("th", { text: f.name })))),
      el("tbody", {}, ...shown.map((r) => el("tr", {}, ...fields.map((f) => {
        const v = r[f.name];
        return el("td", { class: typeof v === "number" || typeof v === "bigint" ? "num" : null, text: cellText(v, f.type) });
      })))),
    );
    document.getElementById("sql-result-wrap").hidden = false;
    statusEl.textContent = `${rows.length.toLocaleString("en-US")} row${rows.length === 1 ? "" : "s"}${rows.length > 500 ? " (first 500 shown)" : ""} · ${ms.toFixed(0)} ms`;
  } catch (e) {
    errEl.textContent = String(e?.message || e);
    errEl.hidden = false;
    document.getElementById("sql-result-wrap").hidden = true;
    statusEl.textContent = "Query failed.";
  } finally {
    runBtn.disabled = false;
  }
}

function setupSQL() {
  document.getElementById("examples").replaceChildren(...EXAMPLES.map(([label, q]) =>
    el("button", { class: "chip", type: "button", text: label, onclick: () => { sqlBox.value = q; runSQL(); } })));
  sqlBox.value = EXAMPLES[0][1];
  runBtn.addEventListener("click", runSQL);
  sqlBox.addEventListener("keydown", (e) => { if ((e.metaKey || e.ctrlKey) && e.key === "Enter") { e.preventDefault(); runSQL(); } });
  const schema = document.getElementById("schema");
  schema.append(el("h3", { text: "Tables" }));
  for (const [t, [desc, cols]] of Object.entries(SCHEMA)) {
    schema.append(el("details", { open: t === "zone_month" ? true : null },
      el("summary", {}, el("code", { text: t })),
      el("div", { class: "note", style: "margin:0 0 2px", text: desc }),
      el("ul", {}, ...Object.entries(cols).map(([c, d]) => el("li", {}, el("code", { text: c }), ` ${d}`)))));
  }
  schema.append(el("details", {},
    el("summary", { text: "Metric columns (all tables except zones)" }),
    el("ul", {}, ...Object.entries(METRIC_DOC).map(([c, d]) => el("li", {}, el("code", { text: c }), ` ${d}`)))));
  schema.append(el("p", { class: "note", text: "Uber/Lyft = 'fhvhv'. Yellow cabs are metered trips from a 1-in-40 sample, each counted 40 times. Six boundary zones the 60th Street line cuts through are their own class." }));
  setupAsk();
}

/* ---------- ask-eval browser ---------- */
const askState = { model: "claude-opus-5-5", filter: "all" };
function setupAsk() {
  seg("a-model", [["claude-opus-5-5", "Opus 5.5"], ["claude-haiku-5-5", "Haiku 5.5"]], askState.model, (v) => { askState.model = v; renderAsk(); });
  seg("a-filter", [["all", "All 32"], ["correct", "Correct"], ["wrong", "Wrong"]], askState.filter, (v) => { askState.filter = v; renderAsk(); });
  renderAsk();
}
function renderAsk() {
  const rows = askRows.filter((r) => r.model === askState.model)
    .filter((r) => askState.filter === "all" || (askState.filter === "correct") === r.correct)
    .sort((a, b) => a.id - b.id);
  const nOk = askRows.filter((r) => r.model === askState.model && r.correct).length;
  const list = document.getElementById("ask-list");
  list.replaceChildren(el("p", { class: "note", text: `${nOk} of 32 correct for ${askState.model === "claude-opus-5-5" ? "Opus 5.5" : "Haiku 5.5"}. Correct means the result matched the hand-written answer.` }),
    ...rows.map((r) => {
      const zonesOnly = r.sql && /\bzones\b/.test(r.sql) && !/\b(zone_day|zone_day_do|class_hour|od_month)\b/.test(r.sql);
      return el("div", { class: "q" },
        el("div", { class: "qhead" },
          el("div", {}, el("b", { text: `${r.id}. ` }), r.question),
          el("span", { class: `badge ${r.correct ? "ok" : "no"}`, text: r.correct ? "✓ correct" : "✗ wrong" })),
        el("div", { class: "note", style: "margin:2px 0" }, `${r.category} · ${r.seconds != null ? `${r.seconds}s` : ""}${r.cost_usd != null ? ` · $${r.cost_usd}` : ""}`),
        r.sql ? el("pre", { class: "code", text: r.sql }) : el("p", { class: "note", text: r.error ? `No SQL: ${r.error}` : "No SQL (the assistant declined)." }),
        r.explanation ? el("div", { class: "note", text: r.explanation }) : null,
        el("details", {}, el("summary", { text: "Hand-written answer SQL" }), el("pre", { class: "code", text: r.gold_sql || "(none: the question cannot be answered from this data)" })),
        zonesOnly ? el("button", { class: "chip", type: "button", text: "Run this in the playground", onclick: () => { sqlBox.value = r.sql; sqlBox.scrollIntoView({ behavior: "smooth", block: "center" }); runSQL(); } }) : null,
      );
    }));
}

/* ---------- boot ---------- */
renderTiles();
setupMap();
setupEvents();
setupFindings();
setupIncome();
setupSQL();
darkMode.addEventListener("change", recolor);
