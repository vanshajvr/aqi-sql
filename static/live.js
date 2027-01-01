// Latest Readings board: a city summary, what that level means for health,
// pollutant tiles, a MapLibre map with a station panel, and rankings. Data
// comes from our own /api/latest (api/latest.py), which asks OpenAQ for the
// newest readings at the 37 stations; the key stays on the server.
//
// Why not CPCB's own live API: data.gov.in started refusing connections in
// October 2026. OpenAQ carries the same stations but lags real time by a few
// days, so the board leads with the date of the readings, and the health card
// says what a level MEANS rather than telling people what to do today.
//
// Categories use CPCB's per-pollutant bands. They're defined for 24-hour (CO,
// O3: 8-hour) averages, so for a single hourly reading they're indicative.
const LIVE_API_BASE = window.AQI_API_BASE || "";
const { BASEMAP_STYLE: LIVE_STYLE, DELHI: LIVE_DELHI, shortStationName: liveShort, recolourBasemap: liveRecolour } = window.GLBase;

const BANDS = ["Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe"];
const BAND_COLORS = {     // same category colours as the rest of the dashboard
  "Good": "#3fb950", "Satisfactory": "#7ee787", "Moderate": "#d29922",
  "Poor": "#db6d28", "Very Poor": "#f85149", "Severe": "#a40e26",
};
// CPCB band edges (upper bound of each band; the last is a display cap for Severe)
// Text in a band's colour uses a CSS variable, so it stays readable in the
// light theme (where e.g. the pale "Satisfactory" green would vanish on white)
const BAND_TEXT = { "Good": "var(--band-good)", "Satisfactory": "var(--band-satisfactory)",
  "Moderate": "var(--band-moderate)", "Poor": "var(--band-poor)", "Very Poor": "var(--band-very-poor)",
  "Severe": "var(--band-severe)" };
const EDGES = {
  pm25: [30, 60, 90, 120, 250, 380], pm10: [50, 100, 250, 350, 430, 510],
  no2: [40, 80, 180, 280, 400, 520], o3: [50, 100, 168, 208, 748, 1000],
  so2: [40, 80, 380, 800, 1600, 2000], co: [1, 2, 10, 17, 34, 50],
};
const LABELS = { pm25: "PM2.5", pm10: "PM10", no2: "NO₂", o3: "O₃", so2: "SO₂", co: "CO" };
const ORDER = ["pm25", "pm10", "no2", "o3", "so2", "co"];

// CPCB's own description of each category's possible health impacts
const CPCB_IMPACT = {
  "Good": "Minimal impact.",
  "Satisfactory": "Minor breathing discomfort to sensitive people.",
  "Moderate": "Breathing discomfort to people with lung or heart disease, children and older adults.",
  "Poor": "Breathing discomfort to most people on prolonged exposure.",
  "Very Poor": "Respiratory illness on prolonged exposure.",
  "Severe": "Affects healthy people and seriously impacts those with existing diseases.",
};

// General guidance by category. status: ok | caution | act
const ICONS = {
  exercise: '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
  windows: '<rect x="3" y="3" width="18" height="18" rx="2"/><line x1="12" y1="3" x2="12" y2="21"/><line x1="3" y1="12" x2="21" y2="12"/>',
  mask: '<path d="M4 9c3-2 13-2 16 0v4c-2 4-6 6-8 6s-6-2-8-6z"/><path d="M4 10H2M20 10h2M8 12h8"/>',
  sensitive: '<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8l1 1.1L12 21.2l7.8-7.8 1-1.1a5.5 5.5 0 0 0 0-7.7z"/>',
};
const ADVICE = {
  "Good": { exercise: ["ok", "Fine to exercise outdoors"], windows: ["ok", "Fine to air out your home"],
            mask: ["ok", "Not needed"], sensitive: ["ok", "No special precautions"] },
  "Satisfactory": { exercise: ["ok", "Fine to exercise outdoors"], windows: ["ok", "Fine to air out your home"],
                    mask: ["ok", "Not needed"], sensitive: ["caution", "Very sensitive people: watch for symptoms"] },
  "Moderate": { exercise: ["caution", "Sensitive people: take it easier outdoors"], windows: ["ok", "Fine for most homes"],
                mask: ["ok", "Not needed for most people"], sensitive: ["caution", "Limit long, strenuous time outdoors"] },
  "Poor": { exercise: ["caution", "Move intense workouts indoors"], windows: ["caution", "Keep closed at peak hours"],
            mask: ["caution", "N95 for long periods outdoors"], sensitive: ["act", "Avoid prolonged time outdoors"] },
  "Very Poor": { exercise: ["act", "Avoid outdoor exercise"], windows: ["act", "Keep closed; use a purifier if you have one"],
                 mask: ["act", "Wear an N95 outdoors"], sensitive: ["act", "Stay indoors as much as possible"] },
  "Severe": { exercise: ["act", "No outdoor exercise"], windows: ["act", "Keep closed; run a purifier"],
              mask: ["act", "Wear an N95 outdoors"], sensitive: ["act", "Everyone: limit time outdoors"] },
};
const ADVICE_LABELS = { exercise: "Outdoor exercise", windows: "Windows", mask: "Masks", sensitive: "Sensitive groups" };

let liveDataPromise = null;
let liveMap = null;
const LIVE_FETCH_TIMEOUT_MS = 150000;  // Render waking up (~1 min) + OpenAQ on a cold cache

class LiveDataError extends Error {
  constructor(kind, message, status) {
    super(message);
    this.name = "LiveDataError";
    this.kind = kind;
    this.status = status;
  }
}

async function liveFetchJson(url, what) {
  let resp;
  try {
    resp = await fetch(url, { signal: AbortSignal.timeout(LIVE_FETCH_TIMEOUT_MS) });
  } catch (err) {
    if (err && err.name === "TimeoutError") throw new LiveDataError("timeout", `${what} timed out`);
    throw new LiveDataError("network", `${what} could not be reached (${err && err.message})`);
  }
  if (!resp.ok) throw new LiveDataError("http", `${what} returned ${resp.status}`, resp.status);
  try {
    return await resp.json();
  } catch (err) {
    throw new LiveDataError("parse", `${what} returned an unreadable response`);
  }
}

// One shared request; a failed promise is cleared so "Try again" re-requests.
let liveDayPromise = null;
const LIVE_DAY_TIMEOUT_MS = 150000;    // up to ~1 min of OpenAQ rate limiting on a cold cache

function fetchDayOnce() {
  if (!liveDayPromise) {
    liveDayPromise = (async () => {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), LIVE_DAY_TIMEOUT_MS);
      try {
        const resp = await fetch(`${LIVE_API_BASE}/api/latest/day`, { signal: ctrl.signal });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        return (await resp.json()).day;
      } finally {
        clearTimeout(timer);
      }
    })().catch((err) => { liveDayPromise = null; throw err; });
  }
  return liveDayPromise;
}

function fetchLiveOnce() {
  if (!liveDataPromise) {
    const p = liveFetchJson(`${LIVE_API_BASE}/api/latest`, "Latest-readings endpoint");
    liveDataPromise = p;
    p.catch(() => { if (liveDataPromise === p) liveDataPromise = null; });
  }
  return liveDataPromise;
}

function describeLiveError(err) {
  const unaffected = "The historical analysis is unaffected.";
  if (err && err.kind === "http" && err.status === 503) return `Latest readings aren't configured on this server. ${unaffected}`;
  if (err && err.kind === "http" && err.status === 502) return `OpenAQ, the source of the latest readings, isn't responding right now. ${unaffected}`;
  if (err && err.kind === "timeout") return `The latest readings are taking too long to load. ${unaffected}`;
  if (err && err.kind === "network") return `This site's data service can't be reached right now. ${unaffected}`;
  return `The latest readings couldn't be loaded. ${unaffected}`;
}

// Error + "Try again", built with DOM nodes so error text can't inject markup
function renderLiveError(container, err, onRetry) {
  console.error("[live] load failed:", err);
  container.hidden = false;
  container.className = "map-status map-error";
  container.textContent = "";
  const msg = document.createElement("span");
  msg.textContent = describeLiveError(err);
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "live-retry-btn";
  btn.textContent = "Try again";
  btn.addEventListener("click", () => { btn.disabled = true; btn.textContent = "Loading…"; onRetry(); });
  container.append(msg, " ", btn);
}

// "2026-10-02T14:00:00+05:30" -> { when: "2 Oct, 14:00", age: "4 days ago" }
function readingTime(iso) {
  if (!iso) return { when: "unknown time", age: "" };
  const d = new Date(iso);
  const when = d.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
    hour12: false, timeZone: "Asia/Kolkata" });
  const hours = Math.max(0, (Date.now() - d.getTime()) / 3.6e6);
  const age = hours < 2 ? "just now" : hours < 48 ? `${Math.round(hours)} hours ago` : `${Math.round(hours / 24)} days ago`;
  return { when, age };
}

function hourLabel(iso) {
  return new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false,
    timeZone: "Asia/Kolkata" });
}

// The city's hour-by-hour median over the last 24 hours, with dashed lines
// at the Poor (90), Very Poor (120) and Severe (250) boundaries
function daySparkline(hourly) {
  if (!hourly || hourly.length < 2) return "";
  const W = 320, H = 74, PAD = 4;
  const max = Math.max(260, ...hourly.map((h) => h.median)) * 1.08;
  const x = (i) => PAD + (i * (W - 2 * PAD)) / (hourly.length - 1);
  const y = (v) => H - PAD - (v / max) * (H - 2 * PAD);
  const pts = hourly.map((h, i) => `${x(i).toFixed(1)},${y(h.median).toFixed(1)}`).join(" ");
  const lines = [[90, "Poor"], [120, "Very Poor"], [250, "Severe"]].map(([v, b]) =>
    `<line x1="0" x2="${W}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}" stroke="${BAND_COLORS[b]}" stroke-dasharray="3 4" stroke-width="1" opacity="0.55"/>`).join("");
  const dots = hourly.map((h, i) => `<circle cx="${x(i).toFixed(1)}" cy="${y(h.median).toFixed(1)}" r="2.6"
    fill="${BAND_COLORS[BANDS.find((b, j) => h.median <= EDGES.pm25[j]) || "Severe"]}"><title>${hourLabel(h.time)}: ${Math.round(h.median)} µg/m³</title></circle>`).join("");
  return `<svg class="day-spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img"
      aria-label="City median PM2.5, hour by hour, last 24 hours">${lines}
    <polyline points="${pts}" fill="none" style="stroke:var(--text-muted)" stroke-width="1.6"/>${dots}</svg>
    <div class="day-spark-axis"><span>${hourLabel(hourly[0].time)}</span><span>hour by hour, city median</span><span>${hourLabel(hourly[hourly.length - 1].time)}</span></div>`;
}

function bandOf(v) {
  return BANDS.find((b, j) => v <= EDGES.pm25[j]) || "Severe";
}

// Position (0-1) of a value on a six-band scale where every band has equal width
function scalePos(pollutant, value) {
  const edges = EDGES[pollutant];
  let lo = 0;
  for (let i = 0; i < edges.length; i++) {
    if (value <= edges[i]) return (i + (value - lo) / (edges[i] - lo)) / edges.length;
    lo = edges[i];
  }
  return 1;
}

function scaleBar(pollutant, value, withLabels) {
  const segs = BANDS.map((b) => `<span style="background:${BAND_COLORS[b]}"></span>`).join("");
  const pos = Math.max(0, Math.min(1, scalePos(pollutant, value))) * 100;
  const labels = withLabels
    ? `<div class="band-scale-labels">${BANDS.map((b) => `<span>${b}</span>`).join("")}</div>` : "";
  return `<div class="band-scale"><div class="band-scale-segs">${segs}</div>
    <div class="band-scale-marker" style="left:${pos}%"></div></div>${labels}`;
}

// ---------------------------------------------------------------- board

// The answer card: one number, its category, and what it means in plain terms.
// side: extra HTML under the scale. Also used for other places (near_you.js).
function heroHtml(eyebrow, value, band, side) {
  const color = BAND_TEXT[band];
  const times = (limit) => value / limit;
  const plain = times(60) >= 1.05
    ? `<b>${times(60).toFixed(1)}×</b> India's 24-hour limit for PM2.5`
    : times(60) >= 0.95 ? "Around India's 24-hour limit for PM2.5" : "Within India's 24-hour limit for PM2.5";
  const who = times(15) >= 1.05 ? `${times(15).toFixed(times(15) < 3 ? 1 : 0)}× the WHO guideline (15)`
    : times(15) >= 0.95 ? "around the WHO guideline (15)" : "within the WHO guideline (15)";
  return `
    <div class="live-hero-main">
      <div class="live-eyebrow">${eyebrow}</div>
      <div class="live-hero-row">
        <div class="live-hero-number" data-value="${Math.round(value)}" style="color:${color}">${Math.round(value)}</div>
        <div>
          <div class="live-hero-band" style="color:${color}">${band}</div>
          <div class="live-unit">PM2.5, µg/m³</div>
        </div>
      </div>
    </div>
    <div class="live-hero-side">
      <p class="live-plain">${plain} (60 µg/m³) · ${who}</p>
      ${scaleBar("pm25", value, true)}
      ${side}
    </div>`;
}

function renderHero(city, day, failed) {
  const useDay = day && day.pm25_24h_median != null;
  const shown = document.querySelector("#live-hero .live-hero-number");
  const before = shown ? Number(shown.dataset.value) : 0;
  const basis = useDay ? "24-hour average" : (failed ? "latest hour" : "latest hour, while the 24-hour average loads");
  document.getElementById("live-hero").innerHTML = heroHtml(`Delhi's air · ${basis}`,
    useDay ? day.pm25_24h_median : city.pm25_median, useDay ? day.band : city.pm25_band,
    useDay ? streakLine(day) : failed ? ""
      : `<p class="live-pending"><span class="live-spinner"></span>Working out the 24-hour average…</p>`);
  if (window.Fx) window.Fx.count(document.querySelector("#live-hero .live-hero-number"), before);
}

// ------------------------------------------------ exposure streaks
// How long stations have been above a level, in hours in a row up to their
// latest hour (api/latest.py streaks). Only stretches of 3+ hours are shown.
const STREAK_MIN_HOURS = 3;
const STREAK_LABELS = { severe: "Severe", very_poor: "Very Poor" };
let liveNames = {};

function streakHours(s) {
  return s.at_least ? `${s.hours}+ hours` : `${s.hours} hour${s.hours === 1 ? "" : "s"}`;
}

function longStreaks(day, level) {
  return ((day.streaks || {})[level] || []).filter((s) => s.hours >= STREAK_MIN_HOURS);
}

// One line on the answer card: the single longest stretch, Severe first
function streakLine(day) {
  if (!day || !day.streaks) return "";
  for (const level of ["severe", "very_poor"]) {
    const top = longStreaks(day, level)[0];
    if (!top) continue;
    const name = liveShort(liveNames[top.station_id] || top.station_id);
    return `<p class="live-streak"><b>${name}</b> has been above ${day.streak_levels[level]} µg/m³
      (${STREAK_LABELS[level]}) for <b>${streakHours(top)} in a row</b>.</p>`;
  }
  return "";
}

// Behind the button: every station with a long stretch, at both levels
function renderStreaks(day) {
  const el = document.getElementById("live-streaks");
  if (!el) return;
  if (!day || !day.streaks) { el.hidden = true; return; }
  const column = (level) => {
    const list = longStreaks(day, level);
    const head = `<div class="live-eyebrow">Above ${day.streak_levels[level]} µg/m³ (${STREAK_LABELS[level]})</div>`;
    if (!list.length) return `<div>${head}<p class="hint">No station for ${STREAK_MIN_HOURS} hours or more.</p></div>`;
    const rows = list.slice(0, 8).map((s) => `<button type="button" class="rank-row" data-station="${s.station_id}">
        <span class="rank-name">${liveShort(liveNames[s.station_id] || s.station_id)}</span>
        <span class="rank-track"><span style="width:${Math.min(100, (100 * s.hours) / 24)}%;background:${BAND_COLORS[STREAK_LABELS[level]]}"></span></span>
        <span class="rank-value">${s.hours}${s.at_least ? "+" : ""}h</span></button>`).join("");
    const more = list.length > 8 ? `<p class="hint">and ${list.length - 8} more.</p>` : "";
    return `<div>${head}<p class="hint">${list.length} station${list.length === 1 ? "" : "s"} for ${STREAK_MIN_HOURS}+ hours</p><div class="rank-list">${rows}</div>${more}</div>`;
  };
  el.hidden = false;
  el.innerHTML = `
    <h3>Hours in a row</h3>
    <p class="hint">How long each station's hourly PM2.5 has stayed above a level, up to its latest reading: a long stretch matters more than one bad hour. CPCB defines these levels for 24-hour averages, so against single hours they're a guide. "24+h" means the whole period fetched.</p>
    <div class="grid-2 live-streak-cols">${column("severe")}${column("very_poor")}</div>`;
  el.querySelectorAll(".rank-row").forEach((row) => row.addEventListener("click", () => {
    document.getElementById("live-map").scrollIntoView({ behavior: "smooth", block: "center" });
    if (window.selectLiveStation) window.selectLiveStation(row.dataset.station);
  }));
}

// Behind "See the data behind it": the day in detail
function renderDayDetail(city, day) {
  const el = document.getElementById("live-day");
  if (!el) return;
  const t = readingTime(city.as_of);
  if (!day || day.pm25_24h_median == null) {
    el.innerHTML = `<h3>The last 24 hours</h3><p class="live-pending">${day === undefined
      ? `<span class="live-spinner"></span>Working out the 24-hour average…`
      : "The 24-hour average isn't available right now."}</p>`;
    return;
  }
  const counts = day.band_counts;
  const dist = BANDS.filter((b) => counts[b])
    .map((b) => `<span style="flex:${counts[b]};background:${BAND_COLORS[b]}" title="${b}: ${counts[b]} stations"></span>`).join("");
  const distLegend = BANDS.filter((b) => counts[b])
    .map((b) => `<span><i style="background:${BAND_COLORS[b]}"></i>${b} ${counts[b]}</span>`).join("");
  const peak = day.peak_hour;
  el.innerHTML = `
    <h3>The last 24 hours</h3>
    <p class="hint">City median of ${day.n_stations} stations, to ${hourLabel(day.end)}.</p>
    <div class="live-facts">
      <div><span>Latest hour</span><b style="color:${BAND_TEXT[city.pm25_band]}">${Math.round(city.pm25_median)}</b><small>${city.pm25_band} · ${t.when}</small></div>
      ${peak ? `<div><span>Worst hour</span><b style="color:${BAND_TEXT[bandOf(peak.median)]}">${Math.round(peak.median)}</b><small>${bandOf(peak.median)} · ${hourLabel(peak.time)}</small></div>` : ""}
    </div>
    ${daySparkline(day.hourly)}
    <div class="live-eyebrow" style="margin-top:16px">Stations by category, 24-hour average</div>
    <div class="live-dist">${dist}</div>
    <div class="live-dist-legend">${distLegend}</div>`;
}

function healthHtml(band, basis) {
  const advice = ADVICE[band];
  const tiles = Object.keys(ADVICE_LABELS).map((k) => {
    const [status, text] = advice[k];
    return `<div class="advice-tile advice-${status}">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[k]}</svg>
      <div><div class="advice-label">${ADVICE_LABELS[k]}</div><div class="advice-text">${text}</div></div>
    </div>`;
  }).join("");
  return `
    <h3>What "${band}" means for health</h3>
    <p class="health-impact"><span style="color:${BAND_TEXT[band]}">CPCB:</span> ${CPCB_IMPACT[band]}</p>
    <div class="advice-grid">${tiles}</div>
    <p class="hint live-caveat">${basis} General guidance, not medical advice.</p>`;
}

function renderHealth(city, day, failed) {
  const el = document.getElementById("live-health");
  const useDay = day && day.band;
  if (!useDay && !failed) {
    el.innerHTML = `<h3>What it means for health</h3>
      <p class="live-pending"><span class="live-spinner"></span>Health guidance follows the 24-hour average, like CPCB's AQI. Working it out…</p>`;
    return;
  }
  el.innerHTML = healthHtml(useDay ? day.band : city.pm25_band, useDay
    ? `Based on the 24 hours up to ${hourLabel(day.end)}.`
    : `Based on the latest hour (${readingTime(city.as_of).when}); the 24-hour average isn't available right now.`);
}

function renderPollutants(city) {
  const el = document.getElementById("live-pollutants");
  el.innerHTML = ORDER.filter((p) => city.pollutants[p]).map((p) => {
    const v = city.pollutants[p];
    const value = p === "co" ? v.median.toFixed(2) : Math.round(v.median);
    return `<div class="pollutant-tile">
      <div class="pollutant-tile-head"><span>${LABELS[p]}</span>
        <span class="band-pill" style="color:${BAND_TEXT[v.band]};border-color:${BAND_TEXT[v.band]}">${v.band}</span></div>
      <div class="pollutant-tile-value">${value}<span> ${v.unit}</span></div>
      ${scaleBar(p, v.median, false)}
      <div class="pollutant-tile-foot">latest hour · median of ${v.n_stations} stations</div>
    </div>`;
  }).join("");
}

function renderRanking(elId, list, max) {
  const el = document.getElementById(elId);
  el.innerHTML = list.map((s, i) => `<button type="button" class="rank-row" data-station="${s.station_id}">
      <span class="rank-n">${i + 1}</span><span class="rank-name">${liveShort(s.station_name)}</span>
      <span class="rank-track"><span style="width:${Math.max(4, (100 * s.value) / max)}%;background:${BAND_COLORS[bandOf(s.value)]}"></span></span>
      <span class="rank-value">${Math.round(s.value)}</span></button>`).join("");
  el.querySelectorAll(".rank-row").forEach((row) => row.addEventListener("click", () => {
    document.getElementById("live-map").scrollIntoView({ behavior: "smooth", block: "center" });
    if (window.selectLiveStation) window.selectLiveStation(row.dataset.station);
  }));
}

function renderRankings(data, day) {
  const names = Object.fromEntries(data.stations.map((s) => [s.station_id, s.station_name]));
  const useDay = day && day.most_polluted && day.most_polluted.length;
  const pick = (list, field) => list.map((s) => ({ station_id: s.station_id, station_name: names[s.station_id] || s.station_id, value: s[field] }));
  const most = useDay ? pick(day.most_polluted, "pm25_24h") : pick(data.city.most_polluted, "pm25");
  const clean = useDay ? pick(day.cleanest, "pm25_24h") : pick(data.city.cleanest, "pm25");
  const max = most[0] ? most[0].value : 100;
  renderRanking("live-most", most, max);
  renderRanking("live-clean", clean, max);
  const basis = useDay ? "24-hour average PM2.5, µg/m³" : "Latest hourly PM2.5, µg/m³";
  document.querySelectorAll(".rank-basis").forEach((el) => { el.textContent = basis; });
}

function stationPanelHtml(s) {
  if (!s) return `<div class="gl-detail-empty">Hover a station for its PM2.5.<br>Click one, or pick it from the list, for all its readings.</div>`;
  if (s.pm25 == null) return `<div class="gl-detail-name">${liveShort(s.station_name)}</div><p class="hint">No recent PM2.5 reading.</p>`;
  const day = s.day && s.day.pm25_24h != null ? s.day : null;
  const big = day ? day.pm25_24h : s.pm25;
  const bigBand = day ? day.band_24h : s.pm25_band;
  const color = BAND_TEXT[bigBand];
  const t = readingTime(s.readings.pm25.datetime);
  const rows = ORDER.filter((p) => s.readings[p]).map((p) => {
    const r = s.readings[p];
    return `<div class="live-row"><span>${LABELS[p]}</span>
      <b>${p === "co" ? r.value.toFixed(2) : Math.round(r.value)} <small>${r.unit}</small></b>
      <span class="band-dot" style="background:${BAND_COLORS[r.band]}" title="${r.band}"></span></div>`;
  }).join("");
  return `
    <div class="gl-detail-name">${liveShort(s.station_name)}</div>
    <div class="gl-detail-sub">as of ${t.when} · ${t.age}</div>
    <div class="live-hero-row compact">
      <div class="live-hero-number" style="color:${color}">${Math.round(big)}</div>
      <div><div class="live-hero-band" style="color:${color}">${bigBand}</div><div class="live-unit">PM2.5, µg/m³, ${day ? "24-hour average" : "latest hour"}</div></div>
    </div>
    ${day ? `<div class="live-subfacts">Worst hour <b>${Math.round(day.peak)}</b> at ${hourLabel(day.peak_time)} · latest hour <b>${Math.round(s.pm25)}</b></div>` : ""}
    <div class="gl-detail-section">Latest hour, every pollutant</div>
    <div class="live-rows">${rows}</div>`;
}

// ---------------------------------------------------------------- map

function initLiveMap(data) {
  const container = document.getElementById("live-map");
  const status = document.getElementById("live-map-status");
  if (!container || liveMap || !window.maplibregl) return;
  const stations = data.stations.filter((s) => s.latitude != null && s.longitude != null);
  const byId = Object.fromEntries(stations.map((s) => [s.station_id, s]));
  let dayData = null;
  const shown = (s) => (dayData && s.day && s.day.pm25_24h != null
    ? { v: s.day.pm25_24h, band: s.day.band_24h } : { v: s.pm25, band: s.pm25_band });
  function buildGeojson() {
    const hot = dayData ? dayData.most_polluted : (data.city ? data.city.most_polluted : []);
    const top = new Set(hot.map((s) => s.station_id));
    return { type: "FeatureCollection", features: stations.map((s) => {
      const x = shown(s);
      return { type: "Feature",
        properties: { station_id: s.station_id, name: liveShort(s.station_name), _label: top.has(s.station_id) ? 1 : 0,
                      color: BAND_COLORS[x.band] || "#484f58", pm25: x.v ?? -1, band: x.band || "" },
        geometry: { type: "Point", coordinates: [s.longitude, s.latitude] } };
    }) };
  }
  function updateMapStatus() {
    if (!status) return;
    status.className = "map-status";
    status.innerHTML = `<span class="live-dot live-dot-stale"></span> ${stations.length} stations · colour and size show ${dayData ? "the 24-hour average" : "the latest hour of"} PM2.5; the five most polluted pulse, faster where the air is worse`;
  }
  // Called when /api/latest/day arrives (possibly before the map has loaded)
  window.applyLiveDay = (day) => {
    dayData = day;
    stations.forEach((s) => { s.day = day.stations[s.station_id] || null; });
    if (liveMap && liveMap.getSource("live")) { liveMap.getSource("live").setData(buildGeojson()); updateMapStatus(); }
  };
  if (window._liveDay) window.applyLiveDay(window._liveDay);

  try {
    liveMap = new maplibregl.Map({ container, style: LIVE_STYLE, center: LIVE_DELHI.center, zoom: LIVE_DELHI.zoom,
      minZoom: 8, maxZoom: 15, attributionControl: { compact: true } });
  } catch (err) {
    if (status) status.textContent = "This browser can't draw the map (WebGL is unavailable).";
    return;
  }
  liveMap.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, className: "gl-popup", offset: 14 });
  const detail = document.getElementById("live-detail");
  const search = document.getElementById("live-search");
  let hovered = null, selected = null;

  const radius = ["case", ["<", ["get", "pm25"], 0], 4,
    ["interpolate", ["linear"], ["get", "pm25"], 20, 6, 60, 9, 120, 14, 250, 18]];

  // Heartbeat on the hotspots (the labelled five): two quick rings, then a
  // rest, faster where the air is worse. Driven by one animation loop that
  // rewrites a few paint properties per frame; each band gets its own phase
  // through a "match" expression, since expressions can't read the clock.
  const BEAT_SECONDS = { Severe: 0.85, "Very Poor": 1.1, Poor: 1.4, Moderate: 1.8 };
  const BEAT_DEFAULT = 2.0;
  const RING_SECONDS = 0.9, SECOND_BEAT = 0.22;
  const isHot = ["==", ["get", "_label"], 1];
  const notDim = ["!", ["boolean", ["feature-state", "dim"], false]];

  function byBand(fn) {
    const expr = ["match", ["get", "band"]];
    Object.entries(BEAT_SECONDS).forEach(([band, period]) => expr.push(band, fn(period)));
    expr.push(fn(BEAT_DEFAULT));
    return expr;
  }

  function startHeartbeat() {
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const t0 = performance.now();
    const ring = (offset) => (period) => {
      const t = (((performance.now() - t0) / 1000) % period) - offset;   // seconds since this ring's beat
      return t >= 0 && t < RING_SECONDS ? t / RING_SECONDS : 1;          // 0 -> 1 while expanding, 1 = gone
    };
    const thump = (period) => {
      const t = ((performance.now() - t0) / 1000) % period;
      const bump = (x) => Math.max(0, 1 - Math.abs(x) / 0.09);           // short triangular kick
      return 1 + 0.18 * bump(t - 0.05) + 0.12 * bump(t - 0.05 - SECOND_BEAT);
    };
    const frame = () => {
      // Skip the work while the Analysis view is showing; the loop stays alive
      if (container.offsetParent !== null) {
        [["live-pulse-a", 0], ["live-pulse-b", SECOND_BEAT]].forEach(([layer, offset]) => {
          const p = byBand(ring(offset));
          liveMap.setPaintProperty(layer, "circle-radius", ["*", radius, ["+", 1, ["*", 2.4, p]]]);
          liveMap.setPaintProperty(layer, "circle-stroke-opacity",
            ["case", notDim, ["*", offset ? 0.55 : 0.85, ["^", ["-", 1, p], 2]], 0]);
        });
        liveMap.setPaintProperty("live-dot", "circle-radius",
          ["case", isHot, ["*", radius, byBand(thump)], radius]);
      }
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  }

  function setDim(activeId) {
    stations.forEach((s) => liveMap.setFeatureState({ source: "live", id: s.station_id },
      { dim: activeId != null && s.station_id !== activeId, hover: s.station_id === activeId }));
  }

  function select(id) {
    selected = id;
    const s = byId[id];
    detail.innerHTML = stationPanelHtml(s) + `<button type="button" class="gl-reset">Back to all of Delhi</button>`;
    detail.querySelector(".gl-reset").addEventListener("click", () => {
      selected = null; setDim(null); detail.innerHTML = stationPanelHtml(null); search.value = "";
      liveMap.flyTo({ ...LIVE_DELHI, speed: 1.1 });
    });
    search.value = id;
    setDim(id);
    liveMap.flyTo({ center: [s.longitude, s.latitude], zoom: 12.2, speed: 1.1, essential: true });
  }
  window.selectLiveStation = select;

  liveMap.on("load", () => {
    liveRecolour(liveMap);
    liveMap.addSource("live", { type: "geojson", data: buildGeojson(), promoteId: "station_id" });
    liveMap.addLayer({ id: "live-glow", type: "circle", source: "live", paint: {
      "circle-color": ["get", "color"], "circle-blur": 1,
      "circle-radius": ["*", radius, 2.3],
      "circle-opacity": ["case", ["boolean", ["feature-state", "dim"], false], 0.04,
        ["boolean", ["feature-state", "hover"], false], 0.6, 0.3] } });
    ["live-pulse-a", "live-pulse-b"].forEach((id) => liveMap.addLayer({ id, type: "circle", source: "live",
      filter: isHot, paint: { "circle-color": "rgba(0,0,0,0)", "circle-radius": radius,
        "circle-stroke-color": ["get", "color"], "circle-stroke-width": 1.6, "circle-stroke-opacity": 0 } }));
    liveMap.addLayer({ id: "live-dot", type: "circle", source: "live", paint: {
      "circle-color": ["get", "color"], "circle-radius": radius,
      "circle-opacity": ["case", ["boolean", ["feature-state", "dim"], false], 0.3, 0.95],
      "circle-stroke-color": ["case", ["boolean", ["feature-state", "hover"], false], window.GLBase.overlay().strokeHover, window.GLBase.overlay().stroke],
      "circle-stroke-width": ["case", ["boolean", ["feature-state", "hover"], false], 2.5, 1.2] } });
    liveMap.addLayer({ id: "live-label", type: "symbol", source: "live", filter: ["==", ["get", "_label"], 1],
      layout: { "text-field": ["get", "name"], "text-size": 12, "text-offset": [0, 1.3], "text-anchor": "top",
                "text-font": ["Noto Sans Bold"], "text-optional": true },
      paint: { "text-color": window.GLBase.overlay().label, "text-halo-color": window.GLBase.overlay().halo, "text-halo-width": 1.6 } });
    window.GLBase.followTheme(liveMap, (o) => {
      liveMap.setPaintProperty("live-dot", "circle-stroke-color",
        ["case", ["boolean", ["feature-state", "hover"], false], o.strokeHover, o.stroke]);
      liveMap.setPaintProperty("live-label", "text-color", o.label);
      liveMap.setPaintProperty("live-label", "text-halo-color", o.halo);
    });

    liveMap.on("mousemove", "live-dot", (e) => {
      liveMap.getCanvas().style.cursor = "pointer";
      const id = e.features[0].properties.station_id;
      if (id === hovered) return;
      hovered = id;
      if (!selected) setDim(id);
      const s = byId[id];
      const x = shown(s);
      const t = readingTime(s.last_update);
      popup.setLngLat([s.longitude, s.latitude]).setHTML(`
        <div class="gl-popup-name">${liveShort(s.station_name)}</div>
        <div class="gl-popup-value">${x.v == null ? "no reading" : `${Math.round(x.v)} µg/m³ · ${x.band}`}</div>
        <div class="gl-popup-rank">PM2.5, ${dayData && s.day && s.day.pm25_24h != null ? `24-hour average · latest hour ${Math.round(s.pm25)}` : `latest hour · ${t.when}`} · click for more</div>`).addTo(liveMap);
    });
    liveMap.on("mouseleave", "live-dot", () => {
      liveMap.getCanvas().style.cursor = "";
      hovered = null; popup.remove(); setDim(selected);
    });
    liveMap.on("click", "live-dot", (e) => select(e.features[0].properties.station_id));

    search.innerHTML = `<option value="">Find a station…</option>` + stations.slice()
      .sort((a, b) => liveShort(a.station_name).localeCompare(liveShort(b.station_name)))
      .map((s) => `<option value="${s.station_id}">${liveShort(s.station_name)}${s.pm25 != null ? ` · ${Math.round(s.pm25)}` : ""}</option>`)
      .join("");
    search.addEventListener("change", () => search.value && select(search.value));
    updateMapStatus();
    startHeartbeat();
  });
}

// ---------------------------------------------------------------- load

// "See the data behind it": open / close; the map starts the first time it's shown
function setupMoreToggle(data) {
  const btn = document.getElementById("live-more-btn");
  const more = document.getElementById("live-more");
  if (!btn || !more || btn.dataset.ready) return;
  btn.dataset.ready = "1";
  btn.addEventListener("click", () => {
    const open = more.hidden;
    more.hidden = !open;
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    btn.querySelector(".live-more-label").textContent = open ? "Hide the data" : "See the data behind it";
    if (!open) return;
    if (!liveMap) requestAnimationFrame(() => initLiveMap(data));
    else setTimeout(() => liveMap.resize(), 50);
  });
}

// Saved readings: the recorder's last run (record_live.py, every 4 hours), shown
// while the server fetches. Render's free plan sleeps after 15 idle minutes, so
// the memory cache is often cold and a fresh OpenAQ fetch can take two minutes.
//
// The page changes at most once: placeholders, then either the live readings (a
// warm server answers within SAVED_WAIT_MS or so) or the saved ones, swapped for
// the live ones when all of them are in.
const SAVED_URL = "https://raw.githubusercontent.com/vanshajvr/aqi-sql/map-data/readings.json";
const SAVED_WAIT_MS = 1200;
const SAVED_MAX_AGE_HOURS = 24;
const TOMORROW_WAIT_MS = 5000;         // saved readings on screen: hold the swap for the alert card
const TOMORROW_FIRST_WAIT_MS = 1500;   // only placeholders on screen: don't hold it long

let liveBoard = null;                  // the data on screen
let liveSaved = null;                  // set while that data is the saved copy
let liveReady = false;                 // the live readings are in: too late for the saved ones

// Keeps the station objects the map already holds, updating them in place
function adoptBoard(data) {
  if (!liveBoard) { liveBoard = data; return liveBoard; }
  const fresh = Object.fromEntries(data.stations.map((s) => [s.station_id, s]));
  liveBoard.stations.forEach((s) => Object.assign(s, fresh[s.station_id]));
  liveBoard.city = data.city;
  return liveBoard;
}

// Cross-fades a change where the browser can; elsewhere it just happens
function smoothly(change) {
  const still = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (document.startViewTransition && !still && !document.hidden) {
    // A newer change cuts the fade short, which isn't an error: the change itself still happens
    document.startViewTransition(change).ready.catch(() => {});
  }
  else change();
}

// One line above the board, always there so nothing below it moves.
// state: loading | saved | failed | live
function setStatus(state, text, retry) {
  const el = document.getElementById("live-status");
  if (!el) return;
  el.hidden = false;
  el.className = `map-status live-state live-state-${state}`;
  el.textContent = text;
  if (!retry) return;
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "live-retry-btn";
  btn.textContent = "Try again";
  btn.addEventListener("click", loadLiveBoard);
  el.append(btn);
}

function upTo(iso) {
  const t = readingTime(iso);
  return `up to ${t.when} (${t.age})`;
}

// day: undefined while loading, null if it failed. tomorrow: null leaves the card as it is
function renderBoard(data, day, tomorrow) {
  document.getElementById("live-skeleton").hidden = true;
  document.getElementById("live-board").hidden = false;
  liveNames = Object.fromEntries(data.stations.map((s) => [s.station_id, s.station_name]));
  if (data.city) {
    const failed = day === null;
    renderHero(data.city, day || null, failed);
    renderHealth(data.city, day || null, failed);
    renderDayDetail(data.city, day);
    renderPollutants(data.city);
    renderRankings(data, day || null);
    if (day) {
      window._liveDay = day;
      renderStreaks(day);
      if (window.applyLiveDay) window.applyLiveDay(day);
    }
  }
  renderTomorrow(tomorrow);
  const detail = document.getElementById("live-detail");
  if (!detail.innerHTML.trim()) detail.innerHTML = stationPanelHtml(null);
  setupMoreToggle(data);
}

async function showSaved() {
  try {
    const resp = await fetch(SAVED_URL, { cache: "no-cache" });
    if (!resp.ok) return;
    const saved = await resp.json();
    const age = (Date.now() - new Date(saved.day.end)) / 3.6e6;
    if (liveBoard || liveReady || !saved.latest.city || !(age < SAVED_MAX_AGE_HOURS)) return;
    liveSaved = saved;
    smoothly(() => {
      setStatus("saved", `Saved readings, ${upTo(saved.day.end)}. Fetching the latest…`);
      renderBoard(adoptBoard(saved.latest), saved.day, saved.tomorrow);
    });
  } catch (e) { /* no saved copy: wait for the server */ }
}

async function loadLiveBoard() {
  let savedDone = null;
  if (liveSaved) setStatus("saved", `Saved readings, ${upTo(liveSaved.day.end)}. Fetching the latest…`);
  else {
    setStatus("loading", "Loading the latest readings…");
    if (!liveBoard) {
      document.getElementById("live-skeleton").hidden = false;
      savedDone = new Promise((r) => setTimeout(r, SAVED_WAIT_MS)).then(() => liveReady ? null : showSaved());
    }
  }
  loadNews();
  const failed = () => setStatus("failed", `Saved readings, ${upTo(liveSaved.day.end)}. The live ones aren't available right now. `, true);

  let data;
  const dayLoading = fetchDayOnce().catch(() => null);      // slower: OpenAQ's rate limit
  try {
    data = await fetchLiveOnce();
  } catch (err) {
    await savedDone;
    if (liveSaved) return failed();
    document.getElementById("live-skeleton").hidden = true;
    return renderLiveError(document.getElementById("live-status"), err, loadLiveBoard);
  }
  // No saved copy to show: give the latest hour now, and the 24 hours when they come
  const early = Promise.race([dayLoading.then(() => null), Promise.resolve(savedDone).then(() => {
    if (!liveBoard && !liveReady) smoothly(() => renderBoard(adoptBoard(data), undefined, null));
  })]);
  const day = await dayLoading;
  liveReady = Boolean(day);
  await early;
  if (!day && liveSaved) return failed();
  const tomorrow = day
    ? await Promise.race([fetchTomorrow(), new Promise((r) => setTimeout(r, liveSaved ? TOMORROW_WAIT_MS : TOMORROW_FIRST_WAIT_MS, "late"))]) : null;
  liveSaved = null;
  smoothly(() => {
    setStatus("live", day ? `Latest readings, ${upTo(day.end)}` : "Latest hour only: the 24-hour average isn't available right now.");
    renderBoard(adoptBoard(data), data.city ? day : null, tomorrow === "late" ? null : tomorrow);
  });
  if (tomorrow === "late") fetchTomorrow().then((r) => r && smoothly(() => renderTomorrow(r)));
}

// "Bad air tomorrow?": the analysis's alert rule on today's data and the forecast.
// null if there's no answer (the card is optional).
let tomorrowPromise = null;
function fetchTomorrow() {
  if (!tomorrowPromise) tomorrowPromise = askTomorrow().catch(() => null);
  return tomorrowPromise;
}

async function askTomorrow() {
  let resp = await fetch(`${LIVE_API_BASE}/api/tomorrow`);
  if (!resp.ok) {
    // The server's forecast request can be refused (shared hosting IPs), so
    // fetch the forecast here and let the server apply the rule to it
    const q = new URLSearchParams({ latitude: 28.61, longitude: 77.21, timezone: "Asia/Kolkata", forecast_days: 3,
      hourly: "boundary_layer_height,precipitation",
      daily: "precipitation_sum,wind_direction_10m_dominant,wind_speed_10m_max" });
    const fc = await fetch(`https://api.open-meteo.com/v1/forecast?${q}`);
    if (!fc.ok) return null;
    resp = await fetch(`${LIVE_API_BASE}/api/tomorrow`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(await fc.json()) });
    if (!resp.ok) return null;
  }
  return resp.json();
}

function renderTomorrow(r) {
  const el = document.getElementById("live-tomorrow");
  const next = new Date(Date.now() + 864e5).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
  if (!el || !r || r.date !== next) return;          // a saved or offline answer can be for a day now past
  const day = new Date(`${r.date}T12:00:00+05:30`).toLocaleDateString("en-IN",
    { weekday: "long", day: "numeric", month: "short", timeZone: "Asia/Kolkata" });
  const checks = r.checks.map((c) => `<li class="${c.met ? "met" : "unmet"}">
      <span class="tick" aria-hidden="true">${c.met ? "✓" : "✗"}</span>
      <span>${c.label}: <b>${c.value} ${c.unit}</b> <small>(${c.test})</small></span></li>`).join("");
  el.classList.toggle("alert-on", r.alert);
  el.classList.toggle("paused", !!r.paused);
  if (r.paused) {
    el.innerHTML = `
    <div class="tomorrow-head">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="10" y1="15" x2="10" y2="9"/><line x1="14" y1="15" x2="14" y2="9"/></svg>
      <div><div class="live-eyebrow">Tomorrow · ${day}</div><h3>${r.headline}</h3></div>
    </div>
    <p class="tomorrow-reason">${r.reason}</p>`;
    el.hidden = false;
    return;
  }
  el.innerHTML = `
    <div class="tomorrow-head">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${r.alert
        ? '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>'
        : '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>'}</svg>
      <div><div class="live-eyebrow">Tomorrow · ${day}</div><h3>${r.headline}</h3></div>
    </div>
    <p class="tomorrow-reason">${r.reason}</p>
    <ul class="tomorrow-checks">${checks}</ul>
    ${r.smoke_context ? `<p class="tomorrow-smoke">Wind from the north-west in burning season: crop smoke from Punjab is likely to add to it.</p>` : ""}
    <details class="method"><summary>How this works</summary>
      This is the alert rule chosen in the analysis (rule E): it fires when today is Poor or worse and tomorrow's forecast has a low mixing height and no rain. ${r.track_record}
      Those tests used the actual next-day weather; this uses a forecast (Open-Meteo), so expect more misses. The city average is the mean of the stations, as in the tests (the headline above is their median). The smoke note is context only, not part of the rule.
      <a class="goto-tab" href="/findings#warning">See the analysis &rarr;</a>
    </details>`;
  el.hidden = false;
}

async function loadNews() {
  const card = document.getElementById("live-news-card");
  const list = document.getElementById("live-news");
  if (!card || !list) return;
  try {
    const resp = await fetch(`${LIVE_API_BASE}/api/news`);
    if (!resp.ok) return;
    const items = (await resp.json()).items || [];
    if (!items.length) return;
    const esc = (t) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
    list.innerHTML = items.map((x) => {
      const t = readingTime(x.published);
      return `<li><a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a>
        <span class="news-meta">${esc(x.source)} · ${t.age}</span></li>`;
    }).join("");
    card.hidden = false;
  } catch (e) { /* the strip is optional: stay hidden */ }
}

// Called once, when the Latest Readings mode is first opened (see site.js)
window.initLiveData = function () {
  if (window._liveDataInitStarted) {
    if (liveMap && !document.getElementById("live-more").hidden) setTimeout(() => liveMap.resize(), 50);
    return;
  }
  window._liveDataInitStarted = true;
  window.initNearYou();
  loadLiveBoard();
};
