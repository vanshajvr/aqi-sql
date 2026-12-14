// India Map tab: 48 hours back and 48 ahead. The background is a model (CAMS
// PM2.5, or the mixing height), the dots are official monitors, the moving
// lines are wind. Both PM2.5 layers share one colour scale, so a dot that
// doesn't match its surroundings is a place where monitor and model disagree.
// Data: india_map.json, built every few hours by build_map_data.py and read
// straight from the repository's map-data branch.
(function () {
  const DATA_URL = "https://raw.githubusercontent.com/vanshajvr/aqi-sql/map-data/india_map.json";
  const BOUNDS = { west: 67.5, east: 98, south: 6, north: 37.8 };
  const RAD = Math.PI / 180;
  const FIELD_W = 320, CANVAS_W = 1100;        // computed small, drawn large and clipped to the border
  const STALE_HOURS = 14;
  const PLAY_MS = 650;                         // per 3-hour step
  // One hue per measure, light to dark (dark theme: dark to light). PM2.5 stops
  // sit on CPCB's 24-hour category lines.
  const RAMPS = {
    dark: {
      pm: [[0, "#1b2029"], [30, "#3a2a20"], [60, "#6d3d1b"], [120, "#c25d1c"], [250, "#f89a55"], [400, "#ffe3cb"]],
      lid: [[0, "#cce3fd"], [250, "#6aabf1"], [500, "#2370cd"], [1000, "#143a6b"], [2000, "#1b2029"]],
    },
    light: {
      pm: [[0, "#fdf6ef"], [30, "#fbe0c9"], [60, "#f6bd90"], [120, "#e37a36"], [250, "#a3430f"], [400, "#561f05"]],
      lid: [[0, "#0e3d7e"], [250, "#1b64be"], [500, "#519ced"], [1000, "#b6d5f8"], [2000, "#f1f6fc"]],
    },
  };
  const LABELS = {
    pm: { title: "PM2.5, µg/m³ (3-hour average)", ticks: [0, 60, 120, 250, 400], top: 400 },
    lid: { title: "The lid: how deep a layer pollution can spread into, metres", ticks: [0, 250, 500, 1000, 2000], top: 2000 },
  };
  const NAMED = ["Delhi", "Lucknow", "Patna", "Kolkata", "Mumbai", "Hyderabad", "Bengaluru", "Chennai", "Jaipur", "Guwahati", "Nagpur"];
  const LABEL_LEFT = ["Bengaluru", "Jaipur", "Mumbai"];    // their neighbours' labels run to the right

  let data, states, map, field, at = 0, layer = "pm", wind = true, playing = null, chosen = null, started = false;
  const $ = (id) => document.getElementById(id);
  const theme = () => (document.documentElement.dataset.theme === "light" ? "light" : "dark");
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const still = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const mercator = (lat) => Math.log(Math.tan(Math.PI / 4 + (lat * RAD) / 2));
  const unmercator = (y) => (2 * Math.atan(Math.exp(y)) - Math.PI / 2) / RAD;

  // ---------------------------------------------------------------- colour

  const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  function colourTable(name) {                 // 256 steps over the scale's range
    const stops = RAMPS[theme()][name].map(([v, c]) => [v, rgb(c)]), top = LABELS[name].top;
    const out = new Uint8Array(256 * 3);
    for (let n = 0; n < 256; n++) {
      const v = (n / 255) * top;
      let k = 1;
      while (k < stops.length - 1 && stops[k][0] < v) k++;
      const [a, ca] = stops[k - 1], [b, cb] = stops[k], f = Math.min(1, Math.max(0, (v - a) / (b - a)));
      for (let c = 0; c < 3; c++) out[n * 3 + c] = ca[c] + (cb[c] - ca[c]) * f;
    }
    return out;
  }
  const tableAt = (table, name, v) => Math.min(255, Math.max(0, Math.round((v / LABELS[name].top) * 255))) * 3;
  function colour(v) {
    const t = colourTable("pm"), i = tableAt(t, "pm", v);
    return `rgb(${t[i]},${t[i + 1]},${t[i + 2]})`;
  }

  // ---------------------------------------------------------------- grids

  function lookup(grid) {
    const where = new Int32Array(grid.nx * grid.ny).fill(-1);
    grid.cells.forEach((c, k) => { where[c] = k; });
    return where;
  }
  // The grid points and weights around a place; null if none exist there
  function corners(grid, where, lon, lat) {
    const x = (lon - data.origin[0]) / grid.size, y = (lat - data.origin[1]) / grid.size;
    const i = Math.floor(x), j = Math.floor(y), fx = x - i, fy = y - j, out = [];
    for (const [a, b, w] of [[0, 0, (1 - fx) * (1 - fy)], [1, 0, fx * (1 - fy)], [0, 1, (1 - fx) * fy], [1, 1, fx * fy]]) {
      const c = i + a >= 0 && i + a < grid.nx && j + b >= 0 && j + b < grid.ny ? where[(j + b) * grid.nx + i + a] : -1;
      if (c >= 0 && w > 0) out.push([c, w]);
    }
    return out.length ? out : null;
  }
  function blend(points, series) {
    let total = 0, weight = 0;
    for (const [c, w] of points) if (series[c] !== null) { total += w * series[c]; weight += w; }
    return weight ? total / weight : null;
  }
  const modelAt = (lon, lat, k) => {
    const p = corners(data.pm, data.pm.where, lon, lat);
    return p && blend(p, data.pm.pm25[k]);
  };

  // ---------------------------------------------------------------- the coloured background

  function makeField() {
    const top = mercator(BOUNDS.north), bottom = mercator(BOUNDS.south);
    const aspect = (top - bottom) / ((BOUNDS.east - BOUNDS.west) * RAD);
    const small = document.createElement("canvas"), big = document.createElement("canvas");
    small.width = FIELD_W; small.height = Math.round(FIELD_W * aspect);
    big.width = CANVAS_W; big.height = Math.round(CANVAS_W * aspect);
    const lonOf = (px) => BOUNDS.west + ((px + 0.5) / small.width) * (BOUNDS.east - BOUNDS.west);
    const latOf = (py) => unmercator(top - ((py + 0.5) / small.height) * (top - bottom));
    const weights = (grid) => {                // per pixel: 4 cells and 4 weights
      const n = small.width * small.height, cell = new Int32Array(n * 4).fill(-1), w = new Float32Array(n * 4);
      for (let py = 0; py < small.height; py++) for (let px = 0; px < small.width; px++) {
        (corners(grid, grid.where, lonOf(px), latOf(py)) || []).forEach(([c, v], k) => {
          const i = (py * small.width + px) * 4 + k;
          cell[i] = c; w[i] = v;
        });
      }
      return { cell, w };
    };
    const border = new Path2D();
    const x = (lon) => ((lon - BOUNDS.west) / (BOUNDS.east - BOUNDS.west)) * big.width;
    const y = (lat) => ((top - mercator(lat)) / (top - bottom)) * big.height;
    for (const f of states.features) {
      const polys = f.geometry.type === "MultiPolygon" ? f.geometry.coordinates : [f.geometry.coordinates];
      for (const p of polys) { p[0].forEach(([a, b], i) => border[i ? "lineTo" : "moveTo"](x(a), y(b))); border.closePath(); }
    }
    const mask = document.createElement("canvas");               // where the wind is drawn: India only
    mask.width = big.width; mask.height = big.height;
    const m = mask.getContext("2d");
    m.fill(border);
    const alpha = m.getImageData(0, 0, mask.width, mask.height).data;
    const onLand = (lon, lat) => {
      const px = Math.floor(x(lon)), py = Math.floor(y(lat));
      return px >= 0 && py >= 0 && px < mask.width && py < mask.height && alpha[(py * mask.width + px) * 4 + 3] > 0;
    };
    return { small, big, border, onLand, pm: weights(data.pm), lid: weights(data.wx) };
  }

  function drawField() {
    const { small, big, border } = field, { cell, w } = field[layer];
    const series = layer === "pm" ? data.pm.pm25 : data.wx.lid;
    const k0 = Math.floor(at), k1 = Math.min(k0 + 1, series.length - 1), f = at - k0;
    const now = new Float32Array(series[k0].length);
    for (let c = 0; c < now.length; c++) {
      const a = series[k0][c], b = series[k1][c];
      now[c] = a === null || b === null ? NaN : a + (b - a) * f;
    }
    const ctx = small.getContext("2d"), img = ctx.createImageData(small.width, small.height), table = colourTable(layer);
    for (let n = 0; n < small.width * small.height; n++) {
      let total = 0, weight = 0;
      for (let k = n * 4; k < n * 4 + 4; k++) {
        if (cell[k] < 0 || now[cell[k]] !== now[cell[k]]) continue;
        total += w[k] * now[cell[k]]; weight += w[k];
      }
      if (!weight) continue;
      const i = tableAt(table, layer, total / weight);
      img.data[n * 4] = table[i]; img.data[n * 4 + 1] = table[i + 1]; img.data[n * 4 + 2] = table[i + 2]; img.data[n * 4 + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);
    const out = big.getContext("2d");
    out.clearRect(0, 0, big.width, big.height);
    out.save();
    out.clip(border);
    out.imageSmoothingQuality = "high";
    out.drawImage(small, 0, 0, big.width, big.height);
    out.restore();
    const source = map.getSource("field");
    if (source) { source.play(); map.once("render", () => source.pause()); map.triggerRepaint(); }
  }

  // ---------------------------------------------------------------- monitors

  const step = () => Math.round(at);
  function drawStations() {
    const k = step(), source = map.getSource("stations");
    if (!source) return;
    source.setData({
      type: "FeatureCollection",
      features: data.stations.map((s, id) => ({ s, id })).filter(({ s }) => s.v[k] !== null).map(({ s, id }) => ({
        type: "Feature", id, geometry: { type: "Point", coordinates: [s.lon, s.lat] },
        properties: { id, name: s.name, value: s.v[k], colour: colour(s.v[k]) },
      })),
    });
  }

  // ---------------------------------------------------------------- wind

  const breeze = { parts: [], last: 0 };
  function windAt(lon, lat) {
    if (!field.onLand(lon, lat)) return null;
    const p = corners(data.wx, data.wx.where, lon, lat);
    if (!p) return null;
    const k = step(), u = blend(p, data.wx.u[k]), v = blend(p, data.wx.v[k]);
    return u === null || v === null ? null : [u, v];
  }
  function scatter(p) {
    const b = map.getBounds();
    p.lon = b.getWest() + Math.random() * (b.getEast() - b.getWest());
    p.lat = b.getSouth() + Math.random() * (b.getNorth() - b.getSouth());
    p.age = Math.random() * 90;
    return p;
  }
  function sizeWind() {
    const c = $("india-wind"), box = $("india-map").getBoundingClientRect(), ratio = Math.min(2, window.devicePixelRatio || 1);
    c.width = box.width * ratio; c.height = box.height * ratio;
    breeze.ratio = ratio;
    breeze.parts = Array.from({ length: Math.min(1600, Math.round((box.width * box.height) / 350)) }, () => scatter({}));
  }
  function clearWind() {
    const c = $("india-wind");
    c.getContext("2d").clearRect(0, 0, c.width, c.height);
  }
  function moveWind(ctx) {
    const degrees = 0.0035 * Math.pow(2, 4 - map.getZoom());    // the same speed on screen at every zoom
    ctx.beginPath();
    for (const p of breeze.parts) {
      const w = p.age++ > 90 ? null : windAt(p.lon, p.lat);
      if (!w) { scatter(p); p.age = 0; continue; }
      const a = map.project([p.lon, p.lat]);
      p.lon += (w[0] * degrees) / Math.cos(p.lat * RAD); p.lat += w[1] * degrees;
      const b = map.project([p.lon, p.lat]);
      ctx.moveTo(a.x * breeze.ratio, a.y * breeze.ratio); ctx.lineTo(b.x * breeze.ratio, b.y * breeze.ratio);
    }
    ctx.stroke();
  }
  function windStyle(ctx) {
    ctx.lineWidth = 1.1 * breeze.ratio;
    ctx.strokeStyle = theme() === "light" ? "rgba(40,50,62,0.55)" : "rgba(235,242,250,0.5)";
  }
  function windFrame(t) {
    requestAnimationFrame(windFrame);
    if (!wind || still() || document.hidden || !$("india-map").offsetParent || map.isMoving() || t - breeze.last < 30) return;
    breeze.last = t;
    const c = $("india-wind"), ctx = c.getContext("2d");
    ctx.globalCompositeOperation = "destination-out";           // fade the trails
    ctx.fillStyle = "rgba(0,0,0,0.07)";
    ctx.fillRect(0, 0, c.width, c.height);
    ctx.globalCompositeOperation = "source-over";
    windStyle(ctx);
    moveWind(ctx);
  }
  function stillWind() {                       // reduced motion: short fixed streaks instead
    if (!wind || !still()) return;
    clearWind();
    const ctx = $("india-wind").getContext("2d");
    windStyle(ctx);
    breeze.parts.forEach((p) => { scatter(p); p.age = 0; });
    for (let n = 0; n < 14; n++) moveWind(ctx);
  }

  // ---------------------------------------------------------------- time

  const when = (k) => new Date(data.times[k]).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", weekday: "short", day: "numeric", month: "short", hour: "numeric" });
  const isAhead = (k) => new Date(data.times[k]) > new Date(data.generated);
  const reporting = (k) => data.stations.filter((s) => s.v[k] !== null).length;
  function latestStep() {                      // the newest step most monitors have reached
    const n = data.times.map((_, k) => reporting(k)), most = Math.max(...n);
    for (let k = n.length - 1; k >= 0; k--) if (n[k] && n[k] >= most * 0.6) return k;
    return data.times.findIndex((_, k) => isAhead(k)) - 1;
  }
  function show(value, smooth) {
    const before = step(), first = !show.done;
    at = value; show.done = true;
    drawField();
    if (first || step() !== before || !smooth) {
      const k = step(), n = reporting(k);
      $("india-slider").value = k;
      $("india-slider").setAttribute("aria-valuetext", when(k));
      $("india-when").textContent = when(k);
      $("india-kind").textContent = isAhead(k) ? "Forecast: model only" : n ? `${n} monitors reporting` : "No monitor readings for this time";
      $("india-kind").classList.toggle("ahead", isAhead(k));
      drawStations();
      stillWind();
      if (chosen !== null) drawPanel();
    }
  }
  function pause() {
    if (playing) cancelAnimationFrame(playing);
    playing = null;
    $("india-play").textContent = "▶ Play";
    $("india-play").setAttribute("aria-pressed", "false");
  }
  function play() {
    const end = data.times.length - 1;
    let from = step() >= end ? 0 : step(), start = null;
    $("india-play").textContent = "❚❚ Pause";
    $("india-play").setAttribute("aria-pressed", "true");
    const frame = (t) => {
      if (document.hidden || !$("india-map").offsetParent) return pause();
      start = start ?? t;
      const raw = from + (t - start) / PLAY_MS;
      const value = Math.min(end, still() ? Math.floor(raw) : raw);
      if (value !== at) show(value, true);
      if (raw >= end) { show(end); return pause(); }
      playing = requestAnimationFrame(frame);
    };
    playing = requestAnimationFrame(frame);
  }

  // ---------------------------------------------------------------- side panel

  function drawComparison() {
    const rows = [...data.cities].sort((a, b) => b.model - a.model);
    const top = Math.max(50, ...rows.flatMap((c) => [c.monitors, c.model])), pct = (v) => ((v / top) * 100).toFixed(1);
    $("india-panel").innerHTML = `
      <h3>Monitors against the model</h3>
      <p class="im-note">Average PM2.5 over the last 24 hours. A long line means they disagree. Neither is proof that the other is wrong.</p>
      <div class="im-key"><span><i class="im-dot"></i>Monitors</span><span><i class="im-ring"></i>Model</span></div>
      ${rows.length ? `<table class="im-table"><thead class="sr-only"><tr><th>City</th><th>Chart</th><th>Monitors</th><th>Model</th></tr></thead><tbody>
      ${rows.map((c) => `<tr><th scope="row"><button data-city="${esc(c.city)}">${esc(c.city)}</button></th>
        <td class="im-plot" aria-hidden="true"><div><b style="left:${pct(Math.min(c.monitors, c.model))}%;width:${pct(Math.abs(c.monitors - c.model))}%"></b>
          <i class="im-ring" style="left:${pct(c.model)}%"></i><i class="im-dot" style="left:${pct(c.monitors)}%"></i></div></td>
        <td class="im-num">${c.monitors}</td><td class="im-num im-soft">${c.model}</td></tr>`).join("")}</tbody></table>`
        : '<p class="im-note">Too few monitor readings in the last 24 hours to compare.</p>'}
      <p class="im-note">Click a dot on the map to see one station over time.</p>`;
    $("india-panel").querySelectorAll("[data-city]").forEach((b) => b.addEventListener("click", () => {
      const c = data.cities.find((x) => x.city === b.dataset.city);
      map.flyTo({ center: [c.lon, c.lat], zoom: 8, animate: !still() });
    }));
  }

  function drawPanel() {
    if (chosen === null) return drawComparison();
    const s = data.stations[chosen], k = step(), n = data.times.length;
    const model = data.times.map((_, i) => modelAt(s.lon, s.lat, i));
    const W = 300, H = 170, L = 30, R = 6, T = 10, B = 22;
    const top = Math.max(130, ...s.v.filter((v) => v !== null), ...model.filter((v) => v !== null)) * 1.05;
    const x = (i) => L + (i / (n - 1)) * (W - L - R), y = (v) => H - B - (v / top) * (H - T - B);
    const path = (v) => v.map((p, i) => (p === null ? "" : `${i && v[i - 1] !== null ? "L" : "M"}${x(i).toFixed(1)},${y(p).toFixed(1)}`)).join("");
    const now = data.times.findIndex((_, i) => isAhead(i));
    const grid = (top > 300 ? [0, 120, 250, 400] : [0, 60, 120, 250]).filter((v) => v < top);
    const days = data.times.map((t, i) => [t, i]).filter(([t]) => t.slice(11, 13) === "00");
    const unit = (v) => (v === null ? "no reading" : `${Math.round(v)} µg/m³`);
    $("india-panel").innerHTML = `
      <button class="gl-reset im-back" id="india-back">← All cities</button>
      <h3>${esc(s.name)}</h3>
      <div class="im-read"><div><span><i class="im-dot"></i>Monitor</span><strong>${unit(s.v[k])}</strong></div>
        <div><span><i class="im-ring"></i>Model</span><strong>${unit(model[k])}</strong></div></div>
      <p class="im-note">${esc(when(k))}${isAhead(k) ? " (forecast)" : ""}. Point at the chart to move the map's time.</p>
      <svg id="india-chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="PM2.5 at this station, monitor and model, over four days">
        ${now > 0 ? `<rect class="im-future" x="${x(now - 0.5)}" y="${T}" width="${W - R - x(now - 0.5)}" height="${H - T - B}"/><text x="${x(now - 0.5) + 4}" y="${T + 10}">forecast</text>` : ""}
        ${grid.map((v) => `<line class="im-grid" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text x="${L - 4}" y="${y(v) + 3}" text-anchor="end">${v}</text>`).join("")}
        ${days.map(([t, i]) => `<text x="${x(i)}" y="${H - 7}" text-anchor="${i === n - 1 ? "end" : "middle"}">${new Date(t).toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short" })}</text>`).join("")}
        <path class="im-model" d="${path(model)}"/><path class="im-monitor" d="${path(s.v)}"/>
        <line class="im-now" x1="${x(k)}" x2="${x(k)}" y1="${T}" y2="${H - B}"/>
      </svg>`;
    $("india-back").addEventListener("click", () => { chosen = null; drawPanel(); });
    const chart = $("india-chart");
    chart.addEventListener("pointermove", (e) => {
      const box = chart.getBoundingClientRect(), i = Math.round((((e.clientX - box.left) / box.width) * W - L) / (W - L - R) * (n - 1));
      if (i >= 0 && i < n && i !== step()) { pause(); show(i); }
    });
  }

  function drawLegend() {
    const bar = (name) => {
      const { title, ticks, top } = LABELS[name], t = colourTable(name);
      const stops = Array.from({ length: 21 }, (_, i) => { const c = Math.round((i / 20) * 255) * 3; return `rgb(${t[c]},${t[c + 1]},${t[c + 2]})`; });
      return `<div class="im-legend"><div class="im-legend-title">${title}</div><div class="im-bar" style="background:linear-gradient(90deg,${stops})"></div>
        <div class="im-ticks">${ticks.map((v) => `<span style="left:${(v / top) * 100}%">${v}${v === top ? "+" : ""}</span>`).join("")}</div></div>`;
    };
    $("india-legend").innerHTML = layer === "pm" ? bar("pm") : bar("lid") + bar("pm").replace("PM2.5,", "Dots: PM2.5,");
  }

  // ---------------------------------------------------------------- set-up

  function paintTheme() {
    if (!map.getLayer("sea")) return;
    map.setPaintProperty("sea", "background-color", theme() === "light" ? "#e9eef3" : "#0b0f15");
    map.setPaintProperty("states", "line-color", theme() === "light" ? "rgba(60,70,82,0.45)" : "rgba(214,224,235,0.28)");
    map.setPaintProperty("stations", "circle-stroke-color", theme() === "light" ? "#1f2328" : "#f0f6fc");
    drawLegend(); drawField(); drawStations(); clearWind(); stillWind();
  }

  function build() {
    data.pm.where = lookup(data.pm);
    data.wx.where = lookup(data.wx);
    field = makeField();
    map = new maplibregl.Map({
      container: "india-map", style: { version: 8, sources: {}, layers: [{ id: "sea", type: "background", paint: {} }] },
      bounds: [[68, 6.6], [97.5, 37.2]], fitBoundsOptions: { padding: 12 }, minZoom: 2.5, maxZoom: 10,
      maxBounds: [[52, -6], [113, 47]], dragRotate: false, pitchWithRotate: false, cooperativeGestures: true, attributionControl: false,
    });
    map.touchZoomRotate.disableRotation();
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    map.on("load", () => {
      const { west, east, south, north } = BOUNDS;
      map.addSource("field", { type: "canvas", canvas: field.big, animate: false, coordinates: [[west, north], [east, north], [east, south], [west, south]] });
      map.addLayer({ id: "field", type: "raster", source: "field", paint: { "raster-fade-duration": 0 } });
      map.addSource("states", { type: "geojson", data: states });
      map.addLayer({ id: "states", type: "line", source: "states", paint: { "line-width": ["interpolate", ["linear"], ["zoom"], 3, 0.5, 8, 1.4] } });
      map.addSource("stations", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addLayer({ id: "stations", type: "circle", source: "stations", paint: {
        "circle-color": ["get", "colour"], "circle-radius": ["interpolate", ["linear"], ["zoom"], 3, 2.6, 5, 4.5, 8, 8],
        "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 3, 0.8, 8, 1.6] } });
      for (const name of NAMED) {
        const c = data.cities.find((x) => x.city === name);
        if (!c) continue;
        const el = document.createElement("span");
        el.className = "im-city"; el.textContent = name;
        new maplibregl.Marker({ element: el, anchor: LABEL_LEFT.includes(name) ? "right" : "left", offset: [LABEL_LEFT.includes(name) ? -8 : 8, 0] }).setLngLat([c.lon, c.lat]).addTo(map);
      }
      const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, className: "gl-popup", offset: 10 });
      const near = (e) => map.queryRenderedFeatures([[e.point.x - 8, e.point.y - 8], [e.point.x + 8, e.point.y + 8]], { layers: ["stations"] })
        .sort((a, b) => { const d = (f) => { const p = map.project(f.geometry.coordinates); return Math.hypot(p.x - e.point.x, p.y - e.point.y); }; return d(a) - d(b); })[0];
      map.on("mousemove", (e) => {
        const f = near(e);
        map.getCanvas().style.cursor = f ? "pointer" : "";
        if (!f) return popup.remove();
        const [lon, lat] = f.geometry.coordinates, m = modelAt(lon, lat, step());
        popup.setLngLat([lon, lat]).setHTML(`<div class="gl-popup-name">${esc(f.properties.name)}</div>
          <div class="gl-popup-value">${f.properties.value} µg/m³</div><div>Model here: ${m === null ? "none" : Math.round(m)}</div>`).addTo(map);
      });
      map.on("mouseout", () => popup.remove());
      map.on("click", (e) => { const f = near(e); if (f) { chosen = f.properties.id; drawPanel(); } });
      map.on("movestart", clearWind);
      map.on("moveend", () => { breeze.parts.forEach(scatter); stillWind(); });
      map.on("resize", () => { sizeWind(); stillWind(); });
      sizeWind();
      paintTheme();
      show(latestStep());
      requestAnimationFrame(windFrame);
      $("india-map").dataset.ready = "1";
    });
  }

  function controls() {
    const slider = $("india-slider");
    slider.max = data.times.length - 1;
    slider.addEventListener("input", () => { pause(); show(Number(slider.value)); });
    const ahead = data.times.findIndex((_, k) => isAhead(k));
    $("india-nowmark").style.left = `${((ahead - 0.5) / (data.times.length - 1)) * 100}%`;
    $("india-play").addEventListener("click", () => (playing ? pause() : play()));
    document.querySelectorAll("[data-india-layer]").forEach((b) => b.addEventListener("click", () => {
      layer = b.dataset.indiaLayer;
      document.querySelectorAll("[data-india-layer]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      drawLegend(); drawField();
    }));
    $("india-wind-btn").addEventListener("click", (e) => {
      wind = !wind;
      e.currentTarget.setAttribute("aria-pressed", String(wind));
      clearWind(); stillWind();
    });
    window.addEventListener("themechange", paintTheme);
    const hours = (Date.now() - new Date(data.generated)) / 36e5;
    const made = new Date(data.generated).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
    $("india-updated").textContent = `Updated ${made} IST.${hours > STALE_HOURS ? " This is older than usual: the scheduled update is running late." : ""}`;
  }

  async function read(url) {
    const r = await fetch(url);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  }
  window.initIndiaMap = async function () {
    if (map) return map.resize();
    if (started) return;
    started = true;
    const status = $("india-status");
    status.hidden = false;
    status.textContent = "Loading the map…";
    try {
      if (!window.maplibregl) throw new Error("map library missing");
      [data, states] = await Promise.all([read(DATA_URL), read("static/india_states.json")]);
      $("india-body").hidden = false;          // the map needs its size before it's built
      build(); controls(); drawComparison();
      status.hidden = true;
    } catch (err) {
      started = false;                         // opening the tab again retries
      $("india-body").hidden = true;
      status.textContent = "The map data couldn't be loaded. Try again in a few minutes.";
      console.error("India map:", err);
    }
  };
})();
