// Latest readings for any place in India: the monitor nearest to you, or a
// city you look up. Uses the India map's file (india_map.json on the map-data
// branch, rebuilt every 4 hours), so it never waits for our server and adds no
// OpenAQ requests. Only Delhi is read live (live.js).
//
// The page asks for the visitor's location when it opens and starts with their
// area. Without it (refused, unavailable, no answer, outside India) it shows
// Delhi and says how to turn location on. The location stays here: the
// distances are worked out in the browser.
//
// The first half is plain calculation, tested from tests/test_near_you.py.
const NearYou = (function () {
  const STEPS = 8;            // 24 hours of 3-hour steps
  const MIN_STEPS = 6;        // 18 hours; CPCB's own minimum is 16 of 24 hours
  const NEAR_KM = 25;         // past this, a monitor says little about where you are

  const LOW_LID_M = 550;      // the alert rule's line (api/tomorrow.py), tested on Delhi
  const DEEP_LID_M = 1000;
  const LIGHT_KMH = 12, STRONG_KMH = 29;     // Beaufort scale: a light breeze ends, a fresh one starts
  const STEADY = 0.5;         // below this share of the speed, the directions mostly cancel out
  const COMPASS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"];

  // Names as they appear on stations -> the town people would look for
  const TOWNS = { "New Delhi": "Delhi", "Pimpri-Chinchwad": "Pimpri Chinchwad", "Tirupathi": "Tirupati" };
  const STATIONS = {          // two towns sharing a name, and names without "Place, Town"
    "Shri Shivaji Science College, Amaravati - MPCB": "Amravati",
    "Gurdeo Nagar, Aurangabad - BSPCB": "Aurangabad (Bihar)",
    "Tata Stadium - Jorapokhar - JSPCB": "Jorapokhar",
    "Haldia - WBSPCB": "Haldia",
  };
  const ALSO = {              // other names people type
    "Bengaluru": "Bangalore", "Gurugram": "Gurgaon", "Mumbai": "Bombay", "Kolkata": "Calcutta", "Chennai": "Madras",
    "Thiruvananthapuram": "Trivandrum", "Prayagraj": "Allahabad", "Mysuru": "Mysore", "Puducherry": "Pondicherry",
    "Visakhapatnam": "Vizag", "Varanasi": "Banaras", "Hubballi": "Hubli", "Shivamogga": "Shimoga", "Kalaburgi": "Gulbarga",
    "Tumakuru": "Tumkur", "Kannur": "Cannanore", "Thrissur": "Trichur", "Delhi": "New Delhi", "Kadapa": "Cuddapah",
    "Rajamahendravaram": "Rajahmundry",
  };

  // "Sector - 62, Noida, UP - IMD" -> "Sector - 62, Noida"
  const label = (name) => name.replace(/\s*-\s*[^-,]+$/, "").replace(/,\s*UP$/, "").replace(/_/g, " ");
  const site = (name) => label(name).replace(/,[^,]*$/, "");
  function townOf(name) {
    if (STATIONS[name]) return STATIONS[name];
    const l = label(name);
    if (!l.includes(",")) return null;
    const town = l.slice(l.lastIndexOf(",") + 1).trim();
    return TOWNS[town] || town;
  }

  function km(lat1, lon1, lat2, lon2) {
    const r = Math.PI / 180;
    const h = Math.sin(((lat2 - lat1) * r) / 2) ** 2
      + Math.cos(lat1 * r) * Math.cos(lat2 * r) * Math.sin(((lon2 - lon1) * r) / 2) ** 2;
    return 12742 * Math.asin(Math.sqrt(h));
  }

  // The 24 hours the monitors cover: finished steps when the file was built,
  // ending at the last step at least half the reporting monitors reached. When
  // OpenAQ runs late, that's the latest full day there is, and the page says how
  // old it is, rather than averaging a day the monitors haven't sent yet
  function pastSteps(data) {
    const now = new Date(data.generated);
    return data.times.map((t, k) => k).filter((k) => new Date(data.times[k]) <= now);
  }
  // The last step at least half the reporting monitors reached, or null if none reported
  function readingsEnd(data) {
    const past = pastSteps(data);
    const count = (k) => data.stations.reduce((n, s) => n + (s.v[k] !== null && s.v[k] !== undefined ? 1 : 0), 0);
    const counts = past.map(count), most = Math.max(0, ...counts);
    if (most === 0) return null;
    let end = past.length - 1;
    while (counts[end] * 2 < most) end -= 1;
    return past[end];
  }
  function lastDay(data) {
    const past = pastSteps(data), k = readingsEnd(data);
    let end = k === null ? past.length - 1 : past.indexOf(k);
    // So late that not even 18 hours fit in the file: use the latest 24 hours, which
    // the model covers, rather than a part-day nothing can be averaged over
    if (end + 1 < MIN_STEPS) end = past.length - 1;
    return past.slice(Math.max(0, end - STEPS + 1), end + 1);
  }
  function dayMean(series, steps, least) {
    const v = steps.map((k) => series[k]).filter((x) => x !== null && x !== undefined);
    return v.length >= least ? v.reduce((a, b) => a + b, 0) / v.length : null;
  }
  const median = (list) => {
    const s = [...list].sort((a, b) => a - b), m = s.length >> 1;
    return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
  };

  // Every monitor with its 24-hour average (null if too few readings)
  function monitors(data) {
    const steps = lastDay(data);
    return data.stations.map((s) => ({ name: s.name, label: label(s.name), site: site(s.name), town: townOf(s.name),
      lat: s.lat, lon: s.lon, state: s.state || null, pm25: dayMean(s.v, steps, MIN_STEPS) }));
  }

  // A grid's value at a place, for each 3-hour step: a blend of the points around
  // it. null where the grid has nothing there
  function blendAt(data, grid, series, lat, lon) {
    const x = (lon - data.origin[0]) / grid.size, y = (lat - data.origin[1]) / grid.size;
    const i = Math.floor(x), j = Math.floor(y), fx = x - i, fy = y - j;
    const around = [[0, 0, (1 - fx) * (1 - fy)], [1, 0, fx * (1 - fy)], [0, 1, (1 - fx) * fy], [1, 1, fx * fy]]
      .filter(([a, b]) => i + a >= 0 && i + a < grid.nx && j + b >= 0 && j + b < grid.ny)
      .map(([a, b, w]) => [grid.cells.indexOf((j + b) * grid.nx + i + a), w]).filter(([c, w]) => c >= 0 && w > 0);
    const total = around.reduce((t, [, w]) => t + w, 0);
    if (total < 0.5) return null;             // mostly outside the area the model covers
    return series.map((step) => (around.every(([c]) => step[c] !== null && step[c] !== undefined)
      ? around.reduce((t, [c, w]) => t + w * step[c], 0) / total : null));
  }

  // The pollution model's 24-hour average at a place
  function modelAt(data, lat, lon) {
    const steps = blendAt(data, data.pm, data.pm.pm25, lat, lon);
    return steps && dayMean(steps, lastDay(data), STEPS);
  }

  // The same 24 hours of weather: average mixing height (m), wind speed (km/h)
  // and the direction it came from, null when it kept shifting.
  // u and v point where the wind is going; people name where it comes from
  function weatherAt(data, lat, lon) {
    const g = data.wx, days = lastDay(data);
    const [u, v, lids] = ["u", "v", "lid"].map((k) => blendAt(data, g, g[k], lat, lon));
    if (!u || !v || !lids) return null;
    const lid = dayMean(lids, days, STEPS), mu = dayMean(u, days, STEPS), mv = dayMean(v, days, STEPS);
    if (lid === null || mu === null || mv === null) return null;
    const speed = dayMean(u.map((x, k) => Math.hypot(x, v[k])), days, STEPS);
    const steady = speed > 0 && Math.hypot(mu, mv) / speed >= STEADY;
    const from = ((Math.atan2(-mu, -mv) * 180) / Math.PI + 360) % 360;
    return { lid, speed, from: steady ? COMPASS[Math.round(from / 45) % 8] : null,
      low: lid < LOW_LID_M, deep: lid >= DEEP_LID_M, light: speed < LIGHT_KMH, strong: speed >= STRONG_KMH };
  }

  // kind: "monitor" (one within NEAR_KM), "model" (none), or "outside" India.
  // silent: a closer monitor that had too few readings to use
  function near(data, lat, lon) {
    const all = monitors(data).map((m) => ({ ...m, km: km(lat, lon, m.lat, m.lon) })).sort((a, b) => a.km - b.km);
    const usable = all.filter((m) => m.pm25 !== null);
    const first = usable[0];
    const silent = all[0] && all[0].pm25 === null && all[0].km <= NEAR_KM ? all[0] : null;
    if (first && first.km <= NEAR_KM)
      return { kind: "monitor", pm25: first.pm25, monitor: first, silent, weather: weatherAt(data, lat, lon), others: usable.slice(1, 6).filter((m) => m.km <= 100) };
    const pm25 = modelAt(data, lat, lon);
    if (pm25 === null) return { kind: "outside" };
    return { kind: "model", pm25, silent, weather: weatherAt(data, lat, lon), others: usable.slice(0, 5) };
  }

  function cities(data) {
    const out = new Map();
    for (const m of monitors(data)) {
      if (!m.town) continue;
      if (!out.has(m.town)) out.set(m.town, { name: m.town, also: ALSO[m.town] || "", monitors: [] });
      out.get(m.town).monitors.push(m);
    }
    return [...out.values()].sort((a, b) => a.name.localeCompare(b.name));
  }

  // A city: its middle monitor. With none reporting, the model at its centre
  function city(data, name) {
    const c = cities(data).find((x) => x.name === name);
    if (!c) return null;
    const usable = c.monitors.filter((m) => m.pm25 !== null).sort((a, b) => b.pm25 - a.pm25);
    const mid = (k) => c.monitors.reduce((t, m) => t + m[k], 0) / c.monitors.length;
    const lat = mid("lat"), lon = mid("lon"), weather = weatherAt(data, lat, lon);
    if (usable.length)
      return { kind: "city", name, pm25: median(usable.map((m) => m.pm25)), others: usable, total: c.monitors.length, weather };
    const pm25 = modelAt(data, lat, lon);
    if (pm25 === null) return { kind: "none", name };
    return { kind: "model", name, pm25, silent: null, weather, total: c.monitors.length, others: monitors(data).filter((m) => m.pm25 !== null)
      .map((m) => ({ ...m, km: km(lat, lon, m.lat, m.lon) })).sort((a, b) => a.km - b.km).slice(0, 5) };
  }

  // The India "bad air tomorrow" alert (analysis_plans/india_alert_preregistration.md):
  // only the rest of India passed its test. The plain couldn't be judged, and
  // Delhi keeps its own rule (live.js). TESTED: first bad days warned, of those
  // in the test, per tested city (results/india_alert_test.csv)
  const ALERT = { T: 75, H: 1000, RAIN: 1, BAD: 120 };
  const PLAIN = ["Punjab", "Haryana", "Chandigarh", "Uttar Pradesh", "Bihar"];
  const TESTED = { Kolkata: [5, 5], Guwahati: [5, 5], Jaipur: [3, 3], Mumbai: [2, 3], Pune: [2, 2], Chennai: [1, 5],
    Thiruvananthapuram: [0, 5], Bhopal: [0, 2], Ahmedabad: [0, 1], Hyderabad: [0, 0], Bengaluru: [0, 0], Nagpur: [0, 0] };
  const IST_MS = 5.5 * 3.6e6;

  // Tomorrow (IST, after the file was built): its date and its eight 3-hour steps
  function tomorrowSteps(data) {
    const ist = new Date(new Date(data.generated).getTime() + IST_MS);
    const start = Date.UTC(ist.getUTCFullYear(), ist.getUTCMonth(), ist.getUTCDate() + 1) - IST_MS;
    const ks = data.times.map((t, k) => k).filter((k) => {
      const at = new Date(data.times[k]).getTime();
      return at > start && at <= start + 864e5;
    });
    return ks.length === STEPS ? { ks, date: new Date(start + IST_MS).toISOString().slice(0, 10) } : null;
  }

  // Tomorrow's mean lid and total rain at a place, or null if any step is missing
  function tomorrowAt(data, lat, lon) {
    const g = data.wx, t = tomorrowSteps(data);
    if (!t || !g.rain) return null;
    const lids = blendAt(data, g, g.lid, lat, lon), rain = blendAt(data, g, g.rain, lat, lon);
    if (!lids || !rain) return null;
    const l = t.ks.map((k) => lids[k]), w = t.ks.map((k) => rain[k]);
    if ([...l, ...w].some((v) => v === null)) return null;
    return { date: t.date, lid: l.reduce((a, b) => a + b, 0) / STEPS, rain: w.reduce((a, b) => a + b, 0) };
  }

  // The alert for a place from near() or city(). Needs a measurement: an
  // estimate gets none, like health advice
  function alertFor(data, r) {
    if (r.kind !== "monitor" && r.kind !== "city") return { kind: "estimate" };
    const where = r.kind === "monitor" ? [r.monitor] : r.others;
    const state = where[0].state;
    if (!state) return { kind: "unknown" };
    if (state === "Delhi") return { kind: "delhi" };
    if (PLAIN.includes(state)) return { kind: "plain" };
    const town = r.kind === "city" ? r.name : r.monitor.town;
    const tested = TESTED[town] || null;
    const lat = where.reduce((t, m) => t + m.lat, 0) / where.length, lon = where.reduce((t, m) => t + m.lon, 0) / where.length;
    const w = tomorrowAt(data, lat, lon);
    if (!w) return { kind: "waiting", town, tested };
    const checks = { today: r.pm25 > ALERT.T, lid: w.lid < ALERT.H, rain: w.rain < ALERT.RAIN };
    return { kind: "rest", alert: checks.today && checks.lid && checks.rain, today: r.pm25, ...w, checks, town, tested };
  }

  // "tomorrow" for a forecast date after today in India, "today" once midnight has passed
  // and the file hasn't been rebuilt yet, null when the forecast is for a day already over
  function dayWord(date, now = new Date()) {
    const today = new Date(now.getTime() + IST_MS).toISOString().slice(0, 10);
    return date > today ? "tomorrow" : date === today ? "today" : null;
  }

  // Matches at the start of a name come first, then inside it
  function search(list, text) {
    const q = text.trim().toLowerCase();
    if (!q) return list;
    const rank = (c) => {
      const names = [c.name, c.also].filter(Boolean).map((n) => n.toLowerCase());
      return names.some((n) => n.startsWith(q)) ? 0 : names.some((n) => n.includes(q)) ? 1 : 2;
    };
    return list.map((c) => [rank(c), c]).filter(([r]) => r < 2).sort((a, b) => a[0] - b[0]).map(([, c]) => c);
  }

  return { NEAR_KM, ALERT, TESTED, label, site, townOf, km, readingsEnd, lastDay, monitors, modelAt, weatherAt, near, cities, city, search,
    tomorrowSteps, tomorrowAt, alertFor, dayWord };
})();
if (typeof module !== "undefined") module.exports = NearYou;

// -------------------------------------------------------------------- page

if (typeof window !== "undefined") window.initNearYou = function () {
  const DATA_URL = "https://raw.githubusercontent.com/vanshajvr/aqi-sql/map-data/india_map.json";
  const REFRESH_MS = 30 * 60 * 1000;
  const OLD_HOURS = 14;                  // more than three missed updates
  const PAUSE_HOURS = 24;                // older readings pause the alert (as api/tomorrow.py)
  const ANSWER_MS = 6000;                // no answer to the location request yet: show Delhi meanwhile
  const POOR_FIX_M = 10000;              // a computer without GPS can be placed tens of km off
  const $ = (id) => document.getElementById(id);
  const input = $("place-input"), list = $("place-list"), msg = $("place-msg"), locate = $("place-locate");
  if (!input) return;
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const privacy = msg.textContent;
  const say = (text, problem) => { msg.textContent = text; msg.classList.toggle("problem", Boolean(problem)); };
  const away = (d) => (d < 1 ? "under 1 km" : d < 10 ? `${d.toFixed(1)} km` : `${Math.round(d)} km`);

  let file = null, fetched = 0, request = 0;   // request: only the newest choice may draw
  function load() {
    if (!file || Date.now() - fetched > REFRESH_MS) {
      fetched = Date.now();
      file = fetch(DATA_URL, { cache: "no-cache" }).then((r) => {
        if (!r.ok) throw new Error(r.status);
        return r.json();
      });
      file.catch(() => { file = null; });
    }
    return file;
  }
  const loadFailed = "Couldn't load the readings for India. Check your connection and try again.";

  function monitorRows(rows, names) {
    const max = Math.max(250, ...rows.map((m) => m.pm25));
    return `<div class="place-rows">${rows.map((m) => {
      const band = bandOf(m.pm25);
      return `<div class="place-row"><span class="place-name">${esc(m[names])}${m.km === undefined ? "" : ` <small>${away(m.km)}</small>`}</span>
        <span class="rank-track"><span style="width:${(m.pm25 / max) * 100}%;background:${BAND_COLORS[band]}"></span></span>
        <span class="place-value"><b>${Math.round(m.pm25)}</b> <small>${band}</small></span></div>`;
    }).join("")}</div>`;
  }

  // What the weather does to pollution, not what caused today's level
  const SKY_M = 1500;
  function weatherHtml(w, band) {
    const head = w.low && w.light ? "Weather that tends to trap pollution"
      : w.deep && !w.light ? "Weather that tends to clear pollution" : "Weather that could go either way";
    const wind = w.light ? "Light: pollution lingers."
      : w.strong ? "Strong: thins pollution, but can raise dust."
      : "Moves pollution along, or brings some in.";
    const lid = w.low ? "Low: pollution stays near the ground."
      : w.deep ? "High: plenty of room to spread." : "Middling: some room to spread.";
    const fact = (name, value, text) => `<div class="wx-fact"><div class="advice-label">${name}</div>
      <div class="wx-value">${value}</div><p>${text}</p></div>`;
    // The lowest 1,500 m of sky: haze fills it up to the lid, and the streaks move at the wind's pace
    const sky = `<div class="sky${w.from && w.from.includes("east") ? " from-east" : ""}" aria-hidden="true"
      style="--lid:${Math.round(Math.min(1, w.lid / SKY_M) * 100)}%;--gust:${Math.min(12, Math.max(1.2, 45 / Math.max(w.speed, 1))).toFixed(1)}s;--haze:${BAND_COLORS[band]}">
      <i class="haze"></i><i class="gust"></i><i class="gust"></i><i class="gust"></i></div>`;
    return `<h3>${head}</h3>${sky}
      <div class="wx-facts">
        ${fact("Wind", `${Math.round(w.speed)} km/h <small>${w.from ? `from ${w.from}` : "shifting"}</small>`, wind)}
        ${fact("The lid", `${(Math.round(w.lid / 10) * 10).toLocaleString("en-IN")} m <small>above ground</small>`, lid)}
      </div>
      <details class="method"><summary>What this means</summary>The picture shows the lowest 1,500 m of air: haze up to the lid, streaks at the wind's pace. Averages over the same 24 hours. Weather traps or clears pollution; it isn't where most of it comes from, and this doesn't show why the air is as it is today. These are a weather model's values for an area about 100 km across, not a local weather station's, and rain isn't included. The "low lid" line (550 m) was tested only on Delhi.</details>`;
  }

  const fmtDay = (iso) => new Date(`${iso}T12:00:00+05:30`).toLocaleDateString("en-IN",
    { weekday: "long", day: "numeric", month: "short", timeZone: "Asia/Kolkata" });
  const TEST_LINK = "https://github.com/vanshajvr/aqi-sql/blob/main/analysis_plans/india_alert_preregistration.md";
  const PAUSE_ICON = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="10" y1="15" x2="10" y2="9"/><line x1="14" y1="15" x2="14" y2="9"/></svg>`;
  function tomorrowHtml(a, late, paused) {
    const head = (warn, eyebrow, title, icon) => `<div class="tomorrow-head">${icon || `<svg class="ic"><use href="#${warn ? "i-warn" : "i-check"}"/></svg>`}
      <div><div class="live-eyebrow">${eyebrow}</div><h3>${title}</h3></div></div>`;
    if (a.kind === "plain") return head(false, "Tomorrow", "No alert for the northern plain yet") +
      `<p class="tomorrow-reason">Its monitors logged too few bad-air days to test one: 9 in 19 months, and the test needs 20. The next test is after February 2027.</p>`;
    if (a.kind === "delhi") return head(false, "Tomorrow", "Delhi has its own alert") +
      `<p class="tomorrow-reason">Delhi's rule was built and tested on Delhi's own data.</p><p><button type="button" class="btn" id="place-to-delhi">See Delhi's alert</button></p>`;
    // Readings over a day old: the rule was tested on the same day's, so it waits
    if (paused && (a.kind === "rest" || a.kind === "waiting")) return head(false, "Tomorrow", "Alert paused: waiting for fresh readings", PAUSE_ICON) +
      `<p class="tomorrow-reason">The newest readings end ${esc(paused.when)}, ${esc(paused.age)}, so OpenAQ is running late. The rule was tested on the same day's readings, so it waits for fresh ones rather than guess.</p>`;
    const where = a.tested
      ? (a.tested[1] ? `Tested in ${esc(a.town)}: warned before ${a.tested[0]} of ${a.tested[1]} bad-air spells.`
        : `Tested in ${esc(a.town)}, but it had no bad-air spells to test on.`)
      : "Not tested in your town.";
    if (a.kind === "waiting") return head(false, "Tomorrow", "Tomorrow's forecast isn't in yet") +
      `<p class="tomorrow-reason">The alert needs tomorrow's lid and rain. They arrive with the next weather update, within 12 hours. ${where}</p>`;
    const n = (v, d = 0) => v.toLocaleString("en-IN", { maximumFractionDigits: d });
    const check = (met, label, value, test) => `<li class="${met ? "met" : "unmet"}"><span class="tick" aria-hidden="true">${met ? "✓" : "✗"}</span>
      <span>${label}: <b>${value}</b> <small>(${test})</small></span></li>`;
    const day = NearYou.dayWord(a.date), Day = day[0].toUpperCase() + day.slice(1);
    // After midnight "today" is the forecast day, so the readings are from before it
    const past = late || day === "today";
    return head(a.alert, `${Day} · ${fmtDay(a.date)}`, a.alert ? `Bad air likely ${day}` : `No bad-air alert for ${day}`) +
      `<p class="tomorrow-reason">${a.alert ? `Polluted ${past ? "in the latest readings" : "today"} and dry ${day}, under a lid: PM2.5 above 120 (Very Poor) is likely.` : "Not all three signs are there."} ${where}</p>
      ${late ? `<p class="tomorrow-reason">Judged on the latest full day of readings, up to ${esc(late)}: newer ones are late.</p>` : ""}
      <ul class="tomorrow-checks">
        ${check(a.checks.today, past ? "Last 24 hours here" : "Today here", `${n(a.today)} µg/m³`, `above ${ALERT_T}`)}
        ${check(a.checks.lid, `${Day}'s lid`, `${n(Math.round(a.lid / 10) * 10)} m`, "below 1,000")}
        ${check(a.checks.rain, `${Day}'s rain`, `${n(a.rain, 1)} mm`, "under 1")}
      </ul>
      <details class="method"><summary>How this works</summary>
        Tested in 12 cities outside the northern plain, on March 2025 to September 2026: it warned before 58% of bad-air spells (18 of 31), with about 2 false alerts a month, and missed most on the southern coast (Chennai, Thiruvananthapuram). It won by one spell against a simpler rule, so treat it as a rough guide. The test used the weather that actually happened; this uses a forecast for an area about 100 km across, so expect more misses. <a href="${TEST_LINK}" target="_blank" rel="noopener">The test and its rules</a>
      </details>`;
  }
  const ALERT_T = NearYou.ALERT.T;

  function show(data, r, fixNote) {
    const steps = NearYou.lastDay(data), end = data.times[steps[steps.length - 1]];
    const old = (Date.now() - new Date(end)) / 3.6e6 > OLD_HOURS;
    const band = bandOf(r.pm25), whose = r.name ? esc(r.name) : "Near you";
    const silent = r.silent ? ` ${esc(r.silent.label)} is closer (${away(r.silent.km)}) but has too few readings.` : "";
    let eyebrow, source, title, hint, basis;
    if (r.kind === "city") {
      const n = r.others.length;
      eyebrow = `${whose} · 24-hour average`;
      source = n === 1 ? `From one monitor: <b>${esc(r.others[0].site)}</b>.` : `The middle value of <b>${n} monitors</b>.`;
      if (r.total > n) source += ` ${r.total - n} more ${r.total - n === 1 ? "has" : "have"} too few readings.`;
      title = `Monitors in ${whose}`;
      hint = "24-hour average PM2.5, µg/m³, highest first.";
      basis = "Based on monitor readings over";
    } else if (r.kind === "monitor") {
      eyebrow = "Near you · 24-hour average";
      source = `Measured at <b>${esc(r.monitor.label)}</b>, ${away(r.monitor.km)} from you.${silent}`;
      title = "Other monitors nearby";
      hint = "24-hour average PM2.5, µg/m³, nearest first.";
      basis = "Based on that monitor's readings over";
    } else {
      eyebrow = `${whose} · 24-hour estimate`;
      source = `<span class="place-estimate">Estimate, not a measurement</span> ${r.name
        ? `${whose}'s ${r.total === 1 ? "only monitor has" : "monitors have"} too few readings right now` : `No monitor with enough readings within ${NearYou.NEAR_KM} km of you`}, so this is a model's figure (CAMS). It can read far too low.${silent}`;
      title = "Nearest monitors";
      hint = "Measured 24-hour average PM2.5, µg/m³, nearest first.";
    }
    const t = readingTime(end);
    const draw = () => {
      $("place-wait").hidden = true;
      $("delhi-view").hidden = true;
      $("place-view").hidden = false;
      if (!r.name) located = true;
      $("place-back-label").textContent = !r.name ? "See Delhi, live" : located ? "Back to your area" : "Back to Delhi";
      $("place-back").onclick = r.name && located ? findMe : toDelhi;
      $("place-view").classList.toggle("estimate", r.kind === "model");
      // Monitors so late the day fell back to the model's: say both times
      const mon = NearYou.readingsEnd(data), m = mon !== null && mon < steps[steps.length - 1] ? readingTime(data.times[mon]) : null;
      $("place-status").className = `map-status live-state live-state-${old || m ? "failed" : "live"}`;
      $("place-status").textContent = m
        ? `Monitor readings are late: the newest are from ${m.when} (${m.age}). Model estimates up to ${t.when}.`
        : `Readings up to ${t.when} (${t.age}). ${old ? "Newer ones are late." : "Updated every 4 hours."}`;
      $("place-hero").innerHTML = heroHtml(eyebrow, r.pm25, band, `<p class="place-source">${source}</p>`);
      $("place-health").innerHTML = r.kind === "model"
        // The model can read far too low, so it mustn't tell anyone masks aren't needed
        ? `<h3>No health advice for this estimate</h3><p class="place-source">Advice needs a measurement, and this model can read far too low. If the air looks hazy or smells of smoke, trust that instead.</p>`
        : healthHtml(band, `${basis} the 24 hours up to ${t.when}.`);
      const a = NearYou.alertFor(data, r);
      const card = $("place-tomorrow");
      // Readings over a day old pause the alert; otherwise a forecast for a day already over is hidden
      const pausedFor = (Date.now() - new Date(end)) / 3.6e6 > PAUSE_HOURS ? t : null;
      card.hidden = a.kind === "estimate" || a.kind === "unknown" || (a.kind === "rest" && !NearYou.dayWord(a.date) && !pausedFor);
      card.classList.toggle("paused", !!pausedFor && (a.kind === "rest" || a.kind === "waiting"));
      card.classList.toggle("alert-on", a.kind === "rest" && a.alert && !card.classList.contains("paused"));
      card.innerHTML = card.hidden ? "" : tomorrowHtml(a, old ? t.when : null, pausedFor);
      if (a.kind === "delhi") $("place-to-delhi").onclick = toDelhi;
      $("place-weather").hidden = !r.weather;
      $("place-weather").innerHTML = r.weather ? weatherHtml(r.weather, band) : "";
      const rows = r.kind === "city" && r.others.length === 1 ? [] : r.others;
      $("place-monitors").hidden = !rows.length;
      $("place-monitors").innerHTML = `<h3>${title}</h3><p class="hint">${hint}</p>${monitorRows(rows, r.kind === "city" ? "site" : "label")}`;
      say(fixNote || privacy);
      if (window.Fx) window.Fx.count($("place-hero").querySelector(".live-hero-number"));
    };
    smoothly(draw);
  }

  function showDelhi() {
    if (!$("delhi-view").hidden) return;
    smoothly(() => { $("place-wait").hidden = true; $("place-view").hidden = true; $("delhi-view").hidden = false; });
  }
  function toDelhi() {                   // chosen, rather than fallen back to
    request++;
    locate.removeAttribute("aria-busy");
    input.value = "";
    if (located) say(privacy);
    else say("Showing Delhi. Turn on location for this site to get your own area's readings.", true);
    showDelhi();
  }
  // Something went wrong: say so, over whatever is on screen, or Delhi if nothing is
  function trouble(text) {
    if ($("place-view").hidden) { showDelhi(); text = `Showing Delhi. ${text}`; }
    say(text, true);
  }

  // ---------------------------------------------------------- location

  let located = false;
  function position() {
    return new Promise((ok, no) => {
      if (!navigator.geolocation) no({ code: 2 });
      else navigator.geolocation.getCurrentPosition(ok, no, { timeout: 15000, maximumAge: 10 * 60 * 1000 });
    });
  }

  async function findMe() {
    const mine = ++request;
    const current = () => mine === request;
    locate.setAttribute("aria-busy", "true");
    say("Finding the monitor nearest to you…");
    const data = load();
    data.catch(() => {});
    const waiting = setTimeout(() => {
      if (current() && !$("place-wait").hidden) trouble("Allow location for this site to get your own area's readings.");
    }, ANSWER_MS);
    try {
      const { coords } = await position();
      let d;
      try { d = await data; } catch (e) { if (current()) trouble(loadFailed); return; }
      if (!current()) return;
      const r = NearYou.near(d, coords.latitude, coords.longitude);
      if (r.kind === "outside") return trouble("You seem to be outside India, and these readings cover only India.");
      input.value = "";
      show(d, r, coords.accuracy > POOR_FIX_M
        ? `Your device gave only a rough location (within about ${Math.round(coords.accuracy / 1000)} km), so the nearest monitor may be wrong. Looking up your city may be better.` : "");
    } catch (err) {
      if (!current()) return;
      trouble(err.code === 1 ? "Turn on location for this site in your browser's settings to get your own area's readings, or look up your city."
        : "Your device couldn't find your location. Turn on its location setting and try again, or look up your city.");
    } finally {
      clearTimeout(waiting);
      if (current()) locate.removeAttribute("aria-busy");
    }
  }
  locate.addEventListener("click", findMe);

  // ------------------------------------------------------------ search

  let options = [], active = -1;
  function close() {
    list.hidden = true;
    active = -1;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }
  function mark(i) {
    active = i;
    [...list.children].forEach((li, k) => li.setAttribute("aria-selected", k === i ? "true" : "false"));
    const li = list.children[i];
    if (!li) return input.removeAttribute("aria-activedescendant");
    input.setAttribute("aria-activedescendant", li.id);
    li.scrollIntoView({ block: "nearest" });
  }
  async function open() {
    let data;
    try { data = await load(); } catch (e) { return trouble(loadFailed); }
    if (document.activeElement !== input) return;
    options = NearYou.search(NearYou.cities(data), input.value);
    list.innerHTML = options.length ? options.map((c, i) => {
      const n = c.monitors.length;
      return `<li role="option" id="place-opt-${i}" data-i="${i}" aria-selected="false">${esc(c.name)} <small>${n} monitor${n === 1 ? "" : "s"}</small></li>`;
    }).join("") : `<li class="none" role="presentation">No monitors there. Try a bigger city nearby, or use your location.</li>`;
    list.hidden = false;
    list.scrollTop = 0;
    input.setAttribute("aria-expanded", "true");
    mark(options.length && input.value.trim() ? 0 : -1);
  }
  async function choose(c) {
    close();
    const mine = ++request;
    locate.removeAttribute("aria-busy");
    input.blur();                                       // puts a phone's keyboard away
    if (c.name === "Delhi") return toDelhi();       // Delhi has the live board
    let data;
    try { data = await load(); } catch (e) { return trouble(loadFailed); }
    if (mine !== request) return;
    const r = NearYou.city(data, c.name);
    if (!r || r.kind === "none") return trouble(`${c.name}'s monitors have too few readings right now.`);
    input.value = c.name;
    show(data, r);
  }
  input.addEventListener("focus", () => { input.select(); open(); });
  input.addEventListener("click", () => { if (list.hidden) open(); });
  input.addEventListener("input", open);
  input.addEventListener("blur", close);
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (list.hidden) return open();
      const n = options.length;
      if (n) mark(e.key === "ArrowDown" ? (active + 1) % n : (active - 1 + n) % n);
    } else if (e.key === "Enter" && !list.hidden && options[active]) { e.preventDefault(); choose(options[active]); }
    else if (e.key === "Escape") close();
  });
  list.addEventListener("mousedown", (e) => e.preventDefault());     // keep focus, so the click lands
  list.addEventListener("click", (e) => {
    const li = e.target.closest("li[data-i]");
    if (li) choose(options[+li.dataset.i]);
  });

  findMe();
};
