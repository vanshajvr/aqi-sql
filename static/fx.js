// fx.js: small movements on the cards. Numbers count up when they come into
// view, a soft light follows the pointer, and small tiles tilt towards it.
// The entrances, growing bars and the weather card's sky are CSS (site.css).
// Everything is skipped for people who ask their device for less motion.
(function () {
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const COUNT_MS = 900;
  const ease = (t) => 1 - (1 - t) ** 3;

  // "2.1×" counts from 0.0× to 2.1×. Text with no number, or several ("8–18%"), is left alone
  function count(el, from) {
    if (!el || still || document.hidden) return;
    const full = el.textContent, m = full.match(/^(\D*)(\d[\d,]*(?:\.\d+)?)(\D*)$/);
    if (!m) return;
    const to = Number(m[2].replace(/,/g, "")), places = (m[2].split(".")[1] || "").length, start = from || 0;
    if (start === to) return;
    const run = (el._fx = (el._fx || 0) + 1), t0 = performance.now();
    const step = (now) => {
      if (el._fx !== run) return;
      const t = Math.min(1, Math.max(0, (now - t0) / COUNT_MS));
      el.textContent = t === 1 ? full
        : m[1] + (start + (to - start) * ease(t)).toLocaleString("en-US", { minimumFractionDigits: places, maximumFractionDigits: places, useGrouping: m[2].includes(",") }) + m[3];
      if (t < 1) requestAnimationFrame(step);
    };
    setTimeout(() => { if (el._fx === run) el.textContent = full; }, COUNT_MS + 400);   // a paused tab still ends on the right number
    requestAnimationFrame(step);
  }
  window.Fx = { count };
  if (still) return;

  document.addEventListener("DOMContentLoaded", () => {
    const seen = new IntersectionObserver((entries) => entries.forEach((e) => {
      if (!e.isIntersecting) return;
      seen.unobserve(e.target);
      count(e.target);
    }), { threshold: 0.4 });
    document.querySelectorAll(".stat > b, .bar-row b").forEach((el) => seen.observe(el));
  });

  if (!window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
  let lit = null;
  document.addEventListener("pointermove", (e) => {
    const card = e.target.closest && e.target.closest(".card");
    if (lit && lit !== card) { lit.style.removeProperty("--rx"); lit.style.removeProperty("--ry"); }
    lit = card;
    if (!card) return;
    const r = card.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
    card.style.setProperty("--mx", `${x}px`);
    card.style.setProperty("--my", `${y}px`);
    if (card.matches(".tile, .stat, .part")) {
      card.style.setProperty("--ry", `${((x / r.width - 0.5) * 7).toFixed(2)}deg`);
      card.style.setProperty("--rx", `${((0.5 - y / r.height) * 7).toFixed(2)}deg`);
    }
  }, { passive: true });
})();
