// site.js: what each page does on load. Every page is static HTML built by
// build_dashboard.py; <body data-page> says which one this is, so only that
// page's maps and data are started. The scripts that draw things (live.js,
// india_map.js, station_map.js, compare.js) are unchanged; this only calls
// their entry points.
//
// Findings shows one chapter at a time. The chapter is in the URL hash
// (/findings#lid), so each one can be linked to, and back/forward work.
(function () {
  const page = document.body.dataset.page;

  function resizeCharts(root) {
    if (!window.Plotly) return;
    root.querySelectorAll(".js-plotly-plot").forEach((gd) => Plotly.Plots.resize(gd));
  }

  function initFindings() {
    const chapters = Array.from(document.querySelectorAll(".chapter[data-ch]"));
    if (!chapters.length) return;
    const ids = chapters.map((c) => c.dataset.ch);
    const toc = Array.from(document.querySelectorAll(".toc a[data-ch]"));
    // India or Delhi first, then only that area's chapters
    const regions = Array.from(document.querySelectorAll(".regions button"));
    const chips = Array.from(document.querySelectorAll(".chips"));
    const regionOf = (id) => chapters.find((c) => c.dataset.ch === id).dataset.group;
    const pn = document.getElementById("chapter-pn");
    const titleOf = (id) => {
      const a = toc.find((x) => x.dataset.ch === id);
      return a ? a.firstChild.textContent.trim() : id;
    };

    function show(id, scroll) {
      if (!ids.includes(id)) id = ids[0];
      chapters.forEach((c) => c.classList.toggle("on", c.dataset.ch === id));
      toc.forEach((a) => a.setAttribute("aria-current", a.dataset.ch === id ? "true" : "false"));
      regions.forEach((b) => b.setAttribute("aria-pressed", b.dataset.region === regionOf(id) ? "true" : "false"));
      chips.forEach((c) => { c.hidden = c.dataset.region !== regionOf(id); });
      const row = chips.find((c) => !c.hidden), chip = row.querySelector('[aria-current="true"]');
      row.scrollLeft = chip.offsetLeft - row.offsetLeft - (row.clientWidth - chip.offsetWidth) / 2;   // phone: keep it in view

      const i = ids.indexOf(id);
      const prev = ids[i - 1], next = ids[i + 1];
      pn.innerHTML =
        (prev ? `<a class="prev" href="#${prev}">Previous<b>${titleOf(prev)}</b></a>` : "") +
        (next ? `<a class="next" href="#${next}">Next<b>${titleOf(next)}</b></a>` : "");

      const shown = chapters[i];
      requestAnimationFrame(() => resizeCharts(shown));
      if (scroll) window.scrollTo(0, 0);
    }

    const fromHash = () => decodeURIComponent(location.hash.slice(1));
    window.addEventListener("hashchange", () => show(fromHash(), true));
    regions.forEach((b) => b.addEventListener("click", () => {
      if (b.getAttribute("aria-pressed") !== "true") location.hash = chapters.find((c) => c.dataset.group === b.dataset.region).dataset.ch;
    }));
    show(fromHash(), false);
  }

  function initExplore() {
    // station_map.js starts the map when its pill is clicked; the map pane is
    // also the one open on arrival, so start it now too.
    const pane = document.getElementById("subtab-station-map");
    if (pane && pane.classList.contains("active") && typeof initStationMap === "function") {
      requestAnimationFrame(initStationMap);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    if (page === "now" && window.initLiveData) requestAnimationFrame(() => window.initLiveData());
    if (page === "map" && window.initIndiaMap) requestAnimationFrame(() => window.initIndiaMap());
    if (page === "findings") initFindings();
    if (page === "explore") initExplore();
  });
})();
