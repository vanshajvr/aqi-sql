// Latest readings for any place in India: the monitor nearest to you, or a
// city you look up. Uses the India map's file (india_map.json on the map-data
// branch, rebuilt every 4 hours), so it never waits for our server and adds no
// OpenAQ requests. Only Delhi is read live (live.js).
//
// The visitor's location is asked for only when they tap the button, and it
// stays here: the distances are worked out in the browser.
//
// The first half is plain calculation, tested from tests/test_near_you.py.
const NearYou = (function () {
  const STEPS = 8;            // 24 hours of 3-hour steps
  const MIN_STEPS = 6;        // 18 hours; CPCB's own minimum is 16 of 24 hours
  const NEAR_KM = 25;         // past this, a monitor says little about where you are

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

  // The last 24 hours of finished steps when the file was built
  function lastDay(data) {
    const now = new Date(data.generated);
    return data.times.map((t, k) => k).filter((k) => new Date(data.times[k]) <= now).slice(-STEPS);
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
      lat: s.lat, lon: s.lon, pm25: dayMean(s.v, steps, MIN_STEPS) }));
  }

  // The model's 24-hour average at a place: a blend of the grid points around it
  function modelAt(data, lat, lon) {
    const g = data.pm, x = (lon - data.origin[0]) / g.size, y = (lat - data.origin[1]) / g.size;
    const i = Math.floor(x), j = Math.floor(y), fx = x - i, fy = y - j;
    const around = [[0, 0, (1 - fx) * (1 - fy)], [1, 0, fx * (1 - fy)], [0, 1, (1 - fx) * fy], [1, 1, fx * fy]]
      .filter(([a, b]) => i + a >= 0 && i + a < g.nx && j + b >= 0 && j + b < g.ny)
      .map(([a, b, w]) => [g.cells.indexOf((j + b) * g.nx + i + a), w]).filter(([c, w]) => c >= 0 && w > 0);
    if (!around.length) return null;
    const total = around.reduce((t, [, w]) => t + w, 0);
    if (total < 0.5) return null;             // mostly outside the area the model covers
    return dayMean(g.pm25.map((step) => {
      const ok = around.every(([c]) => step[c] !== null && step[c] !== undefined);
      return ok ? around.reduce((t, [c, w]) => t + w * step[c], 0) / total : null;
    }), lastDay(data), STEPS);
  }

  // kind: "monitor" (one within NEAR_KM), "model" (none), or "outside" India.
  // silent: a closer monitor that had too few readings to use
  function near(data, lat, lon) {
    const all = monitors(data).map((m) => ({ ...m, km: km(lat, lon, m.lat, m.lon) })).sort((a, b) => a.km - b.km);
    const usable = all.filter((m) => m.pm25 !== null);
    const first = usable[0];
    const silent = all[0] && all[0].pm25 === null && all[0].km <= NEAR_KM ? all[0] : null;
    if (first && first.km <= NEAR_KM)
      return { kind: "monitor", pm25: first.pm25, monitor: first, silent, others: usable.slice(1, 6).filter((m) => m.km <= 100) };
    const pm25 = modelAt(data, lat, lon);
    if (pm25 === null) return { kind: "outside" };
    return { kind: "model", pm25, silent, others: usable.slice(0, 5) };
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
    if (usable.length)
      return { kind: "city", name, pm25: median(usable.map((m) => m.pm25)), others: usable, total: c.monitors.length };
    const mid = (k) => c.monitors.reduce((t, m) => t + m[k], 0) / c.monitors.length;
    const lat = mid("lat"), lon = mid("lon"), pm25 = modelAt(data, lat, lon);
    if (pm25 === null) return { kind: "none", name };
    return { kind: "model", name, pm25, silent: null, total: c.monitors.length, others: monitors(data).filter((m) => m.pm25 !== null)
      .map((m) => ({ ...m, km: km(lat, lon, m.lat, m.lon) })).sort((a, b) => a.km - b.km).slice(0, 5) };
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

  return { NEAR_KM, label, site, townOf, km, lastDay, monitors, modelAt, near, cities, city, search };
})();
if (typeof module !== "undefined") module.exports = NearYou;

// -------------------------------------------------------------------- page

if (typeof window !== "undefined") window.initNearYou = function () {
  const DATA_URL = "https://raw.githubusercontent.com/vanshajvr/aqi-sql/map-data/india_map.json";
  const REFRESH_MS = 30 * 60 * 1000;
  const OLD_HOURS = 14;                  // more than three missed updates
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
        ? `${whose}'s ${r.total === 1 ? "only monitor has" : "monitors have"} too few readings right now` : `No monitor with enough readings within ${NearYou.NEAR_KM} km of you`}, so this comes from a weather and pollution model (CAMS). It blurs whole cities together, and can read far too low where the air is worst.${silent}`;
      title = "Nearest monitors";
      hint = "Measured 24-hour average PM2.5, µg/m³, nearest first.";
    }
    const t = readingTime(end);
    const draw = () => {
      $("delhi-view").hidden = true;
      $("place-view").hidden = false;
      $("place-status").className = `map-status live-state live-state-${old ? "failed" : "live"}`;
      $("place-status").textContent = `Readings up to ${t.when} (${t.age}). ${old ? "Newer ones are late." : "Updated every 4 hours."}`;
      $("place-hero").innerHTML = heroHtml(eyebrow, r.pm25, band, `<p class="place-source">${source}</p>`);
      $("place-health").innerHTML = r.kind === "model"
        // The model can read far too low, so it mustn't tell anyone masks aren't needed
        ? `<h3>No health advice for this estimate</h3><p class="place-source">Advice should rest on a measurement, and this model can read far too low. The monitors below are the closest real readings. If the air looks hazy or smells of smoke, trust that over the estimate.</p>`
        : healthHtml(band, `${basis} the 24 hours up to ${t.when}.`);
      const rows = r.kind === "city" && r.others.length === 1 ? [] : r.others;
      $("place-monitors").hidden = !rows.length;
      $("place-monitors").innerHTML = `<h3>${title}</h3><p class="hint">${hint}</p>${monitorRows(rows, r.kind === "city" ? "site" : "label")}`;
      say(fixNote || privacy);
    };
    smoothly(draw);
  }

  function backToDelhi() {
    request++;
    locate.removeAttribute("aria-busy");
    input.value = "";
    say(privacy);
    if ($("place-view").hidden) return;
    smoothly(() => { $("place-view").hidden = true; $("delhi-view").hidden = false; });
  }
  $("place-back").addEventListener("click", () => { backToDelhi(); input.focus({ preventScroll: true }); });

  // ---------------------------------------------------------- location

  function position() {
    return new Promise((ok, no) => {
      if (!navigator.geolocation) no({ code: 2 });
      else navigator.geolocation.getCurrentPosition(ok, no, { timeout: 15000, maximumAge: 10 * 60 * 1000 });
    });
  }

  locate.addEventListener("click", async () => {
    const mine = ++request;
    locate.setAttribute("aria-busy", "true");
    say("Finding the monitor nearest to you…");
    const data = load();
    data.catch(() => {});
    try {
      const { coords } = await position();
      let d;
      try { d = await data; } catch (e) { if (mine === request) say(loadFailed, true); return; }
      if (mine !== request) return;
      const r = NearYou.near(d, coords.latitude, coords.longitude);
      if (r.kind === "outside") return say("You seem to be outside India, and these readings cover only India. Look up a city instead.", true);
      input.value = "";
      show(d, r, coords.accuracy > POOR_FIX_M
        ? `Your device gave only a rough location (within about ${Math.round(coords.accuracy / 1000)} km), so the nearest monitor may be wrong. Looking up your city may be better.` : "");
    } catch (err) {
      if (mine !== request) return;
      say(err.code === 1 ? "Location is turned off for this site. Look up your city instead, or allow location in your browser's settings."
        : "Your device couldn't find your location. Look up your city instead.", true);
    } finally {
      if (mine === request) locate.removeAttribute("aria-busy");
    }
  });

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
    try { data = await load(); } catch (e) { return say(loadFailed, true); }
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
    if (c.name === "Delhi") return backToDelhi();       // Delhi has the live board
    let data;
    try { data = await load(); } catch (e) { return say(loadFailed, true); }
    if (mine !== request) return;
    const r = NearYou.city(data, c.name);
    if (!r || r.kind === "none") return say(`${c.name}'s monitors have too few readings right now.`, true);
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
};
