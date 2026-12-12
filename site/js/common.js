/* Shared helpers: data loading, formatting, theming, Plotly defaults, tables. */
const MI = (() => {
  const cache = {};
  const loadJSON = (name) => (cache[name] ??= fetch(`data/${name}`).then((r) => {
    if (!r.ok) throw new Error(`${name}: ${r.status}`);
    return r.json();
  }));

  const nf0 = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 });
  const fmt = {
    gbp: (v) => (v == null || isNaN(v) ? "–" : (v < 0 ? "-£" : "£") + nf0.format(Math.abs(Math.round(v)))),
    gbpk: (v) => {
      if (v == null || isNaN(v)) return "–";
      const a = Math.abs(v), s = v < 0 ? "-£" : "£";
      return a >= 1e6 ? `${s}${(a / 1e6).toFixed(2)}m` : `${s}${Math.round(a / 1e3)}k`;
    },
    num: (v, d = 0) => (v == null || isNaN(v) ? "–" : Number(v).toLocaleString("en-GB", { maximumFractionDigits: d, minimumFractionDigits: d })),
    pct: (v, d = 1) => (v == null || isNaN(v) ? "–" : `${(v * 100).toFixed(d)}%`),
    spct: (v, d = 1) => (v == null || isNaN(v) ? "–" : `${v > 0 ? "+" : ""}${(v * 100).toFixed(d)}%`),
    month: (s) => { const [y, m] = s.split("-"); return new Date(+y, +m - 1, 1).toLocaleDateString("en-GB", { month: "short", year: "numeric" }); },
  };

  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const series = (i) => css(`--series-${i}`);

  function layout(extra = {}) {
    const base = {
      paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
      font: { family: css("--font"), size: 12, color: css("--text-secondary") },
      margin: { l: 56, r: 16, t: 10, b: 40 },
      xaxis: { gridcolor: css("--grid"), zeroline: false, linecolor: css("--border"), tickfont: { color: css("--text-secondary") } },
      yaxis: { gridcolor: css("--grid"), zeroline: false, linecolor: css("--border"), tickfont: { color: css("--text-secondary") } },
      hoverlabel: { bgcolor: css("--surface-1"), bordercolor: css("--border"), font: { color: css("--text-primary"), family: css("--font") } },
      legend: { orientation: "h", y: 1.12, x: 0, font: { color: css("--text-primary") } },
      hovermode: "closest",
    };
    const out = { ...base, ...extra };
    out.xaxis = { ...base.xaxis, ...(extra.xaxis || {}) };
    out.yaxis = { ...base.yaxis, ...(extra.yaxis || {}) };
    return out;
  }
  const config = { displaylogo: false, responsive: true, modeBarButtonsToRemove: ["lasso2d", "select2d", "autoScale2d", "toggleSpikelines"] };
  const plot = (el, data, lay = {}) => Plotly.react(el, data, layout(lay), config);

  // ---------- page chrome ----------
  function chrome(active, pages, brand) {
    const saved = (() => { try { return localStorage.getItem("mi-theme"); } catch { return null; } })();
    if (saved) document.documentElement.dataset.theme = saved;
    else if (matchMedia("(prefers-color-scheme: dark)").matches) document.documentElement.dataset.theme = "dark";
    const head = document.createElement("header");
    head.className = "topbar";
    head.innerHTML = `<div class="inner">
      <a class="brand" href="index.html"><span class="logo">${brand.logo}</span>${brand.name}</a>
      <nav class="nav">${pages.map(([href, label]) => `<a href="${href}" class="${href === active ? "active" : ""}">${label}</a>`).join("")}</nav>
      <span class="spacer"></span>
      <button class="iconbtn" id="themeBtn" title="Toggle light/dark">◐ Theme</button>
      <a class="iconbtn" href="${brand.repo}" target="_blank" rel="noopener">GitHub ↗</a></div>`;
    document.body.prepend(head);
    document.getElementById("themeBtn").onclick = () => {
      const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = t;
      try { localStorage.setItem("mi-theme", t); } catch { /* storage may be unavailable */ }
      window.dispatchEvent(new Event("themechange"));
    };
  }

  // ---------- sortable, paged table ----------
  function table(el, rows, cols, opts = {}) {
    const state = { key: opts.sortKey ?? null, dir: opts.sortDir ?? 1, page: 0 };
    const size = opts.pageSize ?? 15;
    function render() {
      let r = [...rows];
      if (state.key != null) r.sort((a, b) => {
        const x = a[state.key], y = b[state.key];
        if (x == null) return 1; if (y == null) return -1;
        return (x > y ? 1 : x < y ? -1 : 0) * state.dir;
      });
      const pages = Math.max(1, Math.ceil(r.length / size));
      state.page = Math.min(state.page, pages - 1);
      const view = opts.pageSize === 0 ? r : r.slice(state.page * size, (state.page + 1) * size);
      el.innerHTML = `<div class="tbl-wrap"><table class="tbl"><thead><tr>${cols.map((c) =>
        `<th class="${c.num ? "num" : ""}" data-k="${c.key}" title="${c.title ?? ""}">${c.label}${state.key === c.key ? `<span class="arrow">${state.dir > 0 ? "▲" : "▼"}</span>` : ""}</th>`).join("")}</tr></thead>
        <tbody>${view.map((row) => `<tr>${cols.map((c) => `<td class="${c.num ? "num" : ""}">${c.fmt ? c.fmt(row[c.key], row) : (row[c.key] ?? "–")}</td>`).join("")}</tr>`).join("")
        || `<tr><td colspan="${cols.length}" class="muted">No rows match.</td></tr>`}</tbody></table></div>
        ${opts.pageSize === 0 ? "" : `<div class="pager"><span>${r.length.toLocaleString("en-GB")} rows</span>
        <span><button data-p="-1">‹ Prev</button> ${state.page + 1} / ${pages} <button data-p="1">Next ›</button></span></div>`}`;
      el.querySelectorAll("th").forEach((th) => th.onclick = () => {
        const k = th.dataset.k; state.dir = state.key === k ? -state.dir : (opts.defaultDesc?.includes(k) ? -1 : 1); state.key = k; render();
      });
      el.querySelectorAll("[data-p]").forEach((b) => b.onclick = () => { state.page = Math.max(0, state.page + +b.dataset.p); render(); });
    }
    render();
    return { update(newRows) { rows = newRows; state.page = 0; render(); } };
  }

  function tile(label, value, delta = "", cls = "") {
    return `<div class="tile"><div class="label">${label}</div><div class="value">${value}</div><div class="delta ${cls}">${delta}</div></div>`;
  }

  function seedBanner(meta, el) {
    if (!el || meta.data_mode === "live") return;
    const seedSrc = Object.entries(meta.sources).filter(([, v]) => v.mode === "seed").map(([k]) => k.replace("boe_", "BoE "));
    el.innerHTML = `<div class="banner"><strong>${meta.data_mode === "seed" ? "Demo data." : "Partly demo data."}</strong>
      ${meta.data_mode === "seed" ? "Every source on this page is synthetic seed data" : `These sources fell back to synthetic seed data: ${seedSrc.join(", ")}`}.
      The scheduled pipeline replaces it with the published HM Land Registry and Bank of England data. See <a href="data.html">Data &amp; quality</a>.</div>`;
  }

  return { loadJSON, fmt, css, series, layout, config, plot, chrome, table, tile, seedBanner };
})();

const LH_PAGES = [["index.html", "Overview"], ["real-estate.html", "Real estate"], ["customer.html", "Customer"],
  ["bank.html", "Bank"], ["data.html", "Data & quality"]];
const LH_BRAND = { name: "London Housing MI", logo: "LH", repo: "https://github.com/MarkBrezina/London-Housing-MI" };
