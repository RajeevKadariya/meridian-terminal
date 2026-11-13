import { api } from "./api.js";
import { priceChart, lineChart, sparklineSVG, compact, fmt } from "./charts.js";

/* ------------------------------------------------------------------ helpers */
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

function num(v, digits = 2) {
  if (v === null || v === undefined || !isFinite(v)) return "—";
  return Number(v).toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: 0 });
}

function signed(v, digits = 2) {
  if (v === null || v === undefined || !isFinite(v)) return "—";
  return (v > 0 ? "+" : "") + num(v, digits);
}

function pctFmt(v, digits = 2) {
  if (v === null || v === undefined || !isFinite(v)) return "—";
  return (v * 100).toFixed(digits) + "%";
}

function dirClass(v) {
  if (v === null || v === undefined || !isFinite(v)) return "flat";
  return v > 0 ? "up" : v < 0 ? "down" : "flat";
}

function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(String(iso).length <= 10 ? iso + "T00:00:00Z" : iso);
  if (isNaN(d)) return String(iso);
  return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "2-digit" });
}

function fmtDateTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d)) return String(iso);
  return d.toLocaleString(undefined, {
    year: "numeric", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit",
  });
}

function timeAgo(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return String(iso);
  const s = (Date.now() - d.getTime()) / 1000;
  if (s < 0) return fmtDateTime(iso);
  if (s < 60) return Math.round(s) + "s ago";
  if (s < 3600) return Math.round(s / 60) + "m ago";
  if (s < 86400) return Math.round(s / 3600) + "h ago";
  if (s < 7 * 86400) return Math.round(s / 86400) + "d ago";
  return fmtDate(iso);
}

function dcBadge(dc) {
  if (!dc) return "";
  return `<span class="dc dc-${esc(dc)}">${esc(dc)}</span>`;
}

function provTitle(field) {
  if (!field || !field.provenance) return "";
  const p = field.provenance;
  const bits = [
    p.source_name || p.source_id,
    p.data_class,
    p.observed_at ? "observed " + p.observed_at : "",
    p.retrieved_at ? "retrieved " + fmtDateTime(p.retrieved_at) : "",
    p.source_url || "",
    (p.transformations || []).join(", "),
  ].filter(Boolean);
  return esc(bits.join(" · "));
}

function fmtField(field) {
  if (!field) return "—";
  const v = field.value;
  if (v === null || v === undefined) return "—";
  const u = String(field.unit || "").toLowerCase();
  if (u === "%" || u === "ratio") return (Number(v) * 100).toFixed(2) + "%";
  if (u === "percent") return Number(v).toFixed(2) + "%";
  if (u === "x") return Number(v).toFixed(2) + "x";
  if (u === "usd/shares") return "$" + num(v, 2);
  if (u === "usd") return "$" + compact(v);
  if (u === "shares") return compact(v);
  if (u === "index") return num(v, 2);
  if (field.currency === "USD") return "$" + compact(v);
  const n = Number(v);
  return num(n, Math.abs(n) < 10 ? 2 : 0);
}

function fieldCell(field, opts = {}) {
  if (!field) return `<span class="na">—</span>`;
  if (field.available === false || field.value === null || field.value === undefined) {
    return `<span class="na" title="${esc(field.reason || "Unavailable")}">n/a</span>`;
  }
  const text = opts.raw ? esc(field.value) : esc(fmtField(field));
  return `<span title="${provTitle(field)}">${text}</span>`;
}

function metric(label, field, opts = {}) {
  if (!field || field.available === false || field.value === null || field.value === undefined) {
    const reason = (field && field.reason) || opts.reason || "Unavailable from enabled sources.";
    return `<div class="metric na">
      <div class="metric-label">${esc(label)} ${dcBadge(field && field.data_class)}</div>
      <div class="metric-value">n/a</div>
      <div class="metric-sub" title="${esc(reason)}">${esc(reason)}</div>
    </div>`;
  }
  const sub = opts.sub || "";
  const text = opts.formatter ? opts.formatter(field.value) : opts.raw ? esc(field.value) : esc(fmtField(field));
  return `<div class="metric">
    <div class="metric-label">${esc(label)} ${dcBadge(field.data_class)}</div>
    <div class="metric-value" title="${provTitle(field)}">${text}</div>
    ${sub ? `<div class="metric-sub">${esc(sub)}</div>` : ""}
  </div>`;
}

function loading(message) {
  return `<div class="loading"><span class="spinner"></span><span>${esc(message)}</span></div>`;
}

function errorPanel(err) {
  return `<div class="error-panel">
    <h3>Request failed</h3>
    <p>${esc(err && err.message ? err.message : String(err))}</p>
    <p class="small muted" style="margin-top:8px">Check that the Meridian server is running and the provider is enabled. Try <code>SOURCES</code> for provider health.</p>
  </div>`;
}

function notice(text, kind = "info") {
  return `<div class="notice ${kind}">${text}</div>`;
}

function statusNote(status) {
  if (!status) return "";
  const bits = [];
  if (status.reason) bits.push(esc(status.reason));
  if (status.errors && status.errors.length) {
    bits.push(...status.errors.map((e) => esc(`${e.provider}: ${e.message}`)));
  }
  if (!bits.length) return "";
  return `<div class="panel-note">${bits.join(" · ")}</div>`;
}

function unavailablePanel(title, obj) {
  return `<div class="panel unavailable">
    <div class="panel-head"><span class="panel-title">${esc(title)}</span><span class="tag">unavailable</span></div>
    <div class="panel-body">
      <div class="unavailable-reason">${esc(obj?.reason || "Not available from the enabled sources.")}
      ${obj?.required_capability ? `<span class="req">Requires: ${esc(obj.required_capability)}</span>` : ""}</div>
    </div>
  </div>`;
}

/* --------------------------------------------------------------- chart queue */
let chartQueue = [];
let chartId = 0;

function queueLine(points, opts = {}) {
  const id = `chart-${++chartId}`;
  chartQueue.push({ type: "line", id, points, opts });
  const h = opts.height || 84;
  return `<div id="${id}" style="height:${h}px"></div>`;
}

function queuePrice(bars, indicators, opts = {}) {
  const id = `chart-${++chartId}`;
  chartQueue.push({ type: "price", id, bars, indicators, opts });
  return `<div id="${id}"></div>`;
}

function flushCharts() {
  for (const item of chartQueue) {
    const el = document.getElementById(item.id);
    if (!el) continue;
    if (item.type === "price") priceChart(el, item.bars, item.indicators, item.opts);
    else lineChart(el, item.points, item.opts);
  }
  chartQueue = [];
}

/* --------------------------------------------------------------- toast/modal */
let toastTimer = null;
function toast(message, kind = "") {
  const el = $("#toast");
  el.textContent = message;
  el.className = `toast ${kind}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 4200);
}

function openModal({ title, body, onMount }) {
  const modal = $("#modal");
  modal.innerHTML = `<div class="modal-card">
    <div class="modal-head"><span class="modal-title">${esc(title)}</span>
      <button class="btn small" id="modal-close">Close</button></div>
    <div class="modal-body">${body}</div>
  </div>`;
  modal.classList.remove("hidden");
  $("#modal-close").onclick = closeModal;
  modal.onclick = (ev) => { if (ev.target === modal) closeModal(); };
  if (onMount) onMount(modal);
}

function closeModal() {
  const modal = $("#modal");
  modal.classList.add("hidden");
  modal.innerHTML = "";
}

/* -------------------------------------------------------------------- state */
const COMMANDS = [
  { cmd: "MARKET", hint: "overview" },
  { cmd: "NEWS", hint: "headlines" },
  { cmd: "ECON", hint: "macro" },
  { cmd: "SCREEN", hint: "directory" },
  { cmd: "COMPARE", hint: "companies" },
  { cmd: "PORT", hint: "portfolio" },
  { cmd: "WATCH", hint: "lists" },
  { cmd: "SOURCES", hint: "registry" },
  { cmd: "HELP", hint: "keys" },
];

let selectedPortfolio = null;

function navigate(route) {
  location.hash = "#/" + encodeURIComponent(route);
}

function currentRoute() {
  const raw = decodeURIComponent(location.hash.replace(/^#\/?/, "")).trim();
  return raw || "MARKET";
}

function setActiveNav(route) {
  $$(".nav-item").forEach((el) => {
    el.classList.toggle("active", el.dataset.cmd === route);
  });
}

/* --------------------------------------------------------------------- boot */
async function boot() {
  renderNav();
  tickClock();
  setInterval(tickClock, 1000);
  await checkHealth();
  setInterval(checkHealth, 60000);
  bindCommand();
  bindKeys();
  window.addEventListener("hashchange", route);
  await route();
}

function renderNav() {
  const nav = $("#navbar");
  nav.innerHTML = COMMANDS.map((c, i) =>
    `<button class="nav-item" data-cmd="${c.cmd}" title="${esc(c.hint)} (Alt+${i + 1})">
      <span>${esc(c.cmd)}</span><span class="k">${i + 1}</span>
    </button>`
  ).join("");
  $$(".nav-item", nav).forEach((el) => {
    el.onclick = () => navigate(el.dataset.cmd);
  });
}

function tickClock() {
  const d = new Date();
  $("#clock").textContent = d.toLocaleTimeString(undefined, { hour12: false });
}

async function checkHealth() {
  const el = $("#health");
  try {
    const h = await api.get("/api/v1/health");
    el.className = "health ok";
    el.querySelector(".health-text").textContent =
      `${h.providers_enabled} sources · ${h.price_provider ? "quotes: " + h.price_provider : "no quote feed"}`;
    $("#status-right").textContent = `v${h.version} · ${h.database}`;
  } catch {
    el.className = "health bad";
    el.querySelector(".health-text").textContent = "offline";
  }
}

function bindCommand() {
  const form = $("#cmd-form");
  const input = $("#cmd-input");
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    const raw = input.value.trim();
    if (!raw) return;
    input.value = "";
    const up = raw.toUpperCase();
    if (COMMANDS.some((c) => c.cmd === up)) {
      navigate(up);
      return;
    }
    if (/^[A-Za-z][A-Za-z0-9.\-]{0,9}$/.test(raw)) {
      navigate(up);
      return;
    }
    navigate("SEARCH:" + raw);
  });
}

function bindKeys() {
  document.addEventListener("keydown", (ev) => {
    const tag = (ev.target.tagName || "").toLowerCase();
    const typing = tag === "input" || tag === "textarea" || tag === "select";
    if (ev.key === "/" && !typing) {
      ev.preventDefault();
      $("#cmd-input").focus();
    } else if (ev.key === "Escape") {
      if (!$("#modal").classList.contains("hidden")) closeModal();
      else if (typing) ev.target.blur();
    } else if (ev.altKey && /^[1-9]$/.test(ev.key)) {
      const idx = Number(ev.key) - 1;
      if (COMMANDS[idx]) { ev.preventDefault(); navigate(COMMANDS[idx].cmd); }
    }
  });
}

/* ------------------------------------------------------------------- router */
async function route() {
  const routeName = currentRoute();
  const upper = routeName.toUpperCase();
  const known = COMMANDS.some((c) => c.cmd === upper);
  setActiveNav(known ? upper : "");
  try {
    if (known) return await renderCommand(upper);
    if (upper.startsWith("SEARCH:")) return await renderSearch(routeName.slice(7));
    return await renderStock(routeName);
  } catch (err) {
    $("#view").innerHTML = errorPanel(err);
  }
}

function renderCommand(cmd) {
  switch (cmd) {
    case "MARKET": return renderMarket();
    case "NEWS": return renderNews();
    case "ECON": return renderEcon();
    case "SCREEN": return renderScreener();
    case "COMPARE": return renderCompare();
    case "PORT": return renderPortfolio();
    case "WATCH": return renderWatchlists();
    case "SOURCES": return renderSources();
    case "HELP": return renderHelp();
    default: return renderMarket();
  }
}

/* ------------------------------------------------------------------- MARKET */
function indexCard(idx) {
  const v = idx.value || {};
  const chg = idx.change_percent || {};
  const dir = dirClass(chg.value);
  const hist = (idx.history || []).map((p) => p.value).filter((v2) => v2 !== null);
  const color = dir === "up" ? "#2fbf71" : dir === "down" ? "#ef5350" : "#4cc2ff";
  return `<div class="panel index-card">
    <div class="index-top"><span class="index-name">${esc(idx.name)}</span>${dcBadge(v.data_class)}</div>
    <div class="index-value">${v.available ? num(v.value, 2) : '<span class="na">n/a</span>'}</div>
    <div class="index-change ${dir}">
      ${chg.value !== null && chg.value !== undefined ? signed(chg.value * 100) + "%" : "—"}
      <span class="muted"> · ${idx.change && idx.change.value !== null ? signed(idx.change.value) : "—"}</span>
    </div>
    <div class="index-spark">${sparklineSVG(hist, { width: 220, height: 34, color })}</div>
    <div class="index-time">as of ${esc(idx.observed_at || "—")} · ${esc(v.provenance?.source_name || "")}</div>
  </div>`;
}

function seriesLast(series) {
  const pts = (series.points || []).filter((p) => p.value !== null);
  const last = pts[pts.length - 1];
  const prev = pts[pts.length - 2];
  return { last, prev, delta: last && prev ? last.value - prev.value : null };
}

function seriesTable(seriesList) {
  if (!seriesList || !seriesList.length) {
    return `<div class="panel-body muted small">No series returned.</div>`;
  }
  return `<div class="table-wrap"><table class="data">
    <thead><tr><th>Series</th><th class="num">Last</th><th class="num">Δ</th><th>As of</th><th>Source</th></tr></thead>
    <tbody>${seriesList.map((s) => {
      const { last, delta } = seriesLast(s);
      return `<tr>
        <td>${esc(s.name)}<div class="sub">${esc(s.id)}</div></td>
        <td class="num">${last ? esc(num(last.value, 2)) + (s.units ? ` <span class="sub">${esc(s.units)}</span>` : "") : '<span class="na">—</span>'}</td>
        <td class="num ${dirClass(delta)}">${delta === null ? "—" : signed(delta, 2)}</td>
        <td>${esc(last?.date || "—")}</td>
        <td class="sub">${esc(s.source || "")} ${dcBadge(s.data_class)}</td>
      </tr>`;
    }).join("")}</tbody></table></div>`;
}

function seriesCard(s, opts = {}) {
  const limit = opts.limit || 120;
  const pts = (s.points || []).slice(-limit);
  const { last, delta } = seriesLast({ points: pts });
  const chart = queueLine(pts.map((p) => ({ date: p.date, value: p.value })), {
    height: opts.height || 96,
    color: opts.color || "#4cc2ff",
    tipFormat: (v) => num(v, 2) + (s.units ? " " + s.units : ""),
    valueLabel: s.name,
  });
  return `<div class="panel series-card">
    <div class="panel-head">
      <span class="panel-title">${esc(s.name)}</span>
      <span class="muted small">${esc(s.frequency || "")}</span>
    </div>
    <div class="series-value">${last ? num(last.value, 2) : "—"}<span class="unit">${esc(s.units || "")}</span></div>
    <div class="series-delta ${dirClass(delta)}">${delta === null ? "&nbsp;" : signed(delta, 2)} ${last ? `<span class="muted">· ${esc(last.date)}</span>` : ""}</div>
    ${chart}
    <div class="panel-note">${esc(s.source || "")} ${dcBadge(s.data_class)}</div>
  </div>`;
}

async function renderMarket() {
  const view = $("#view");
  view.innerHTML = loading("Loading market overview…");
  let d;
  try {
    d = await api.get("/api/v1/market/overview");
  } catch (err) {
    view.innerHTML = errorPanel(err);
    return;
  }
  const indices = d.indices || [];
  const rates = d.rates || [];
  const fx = d.fx || [];
  const macro = d.macro || [];
  const treasury = d.treasury;

  let curveChart = "";
  if (treasury && treasury.points && treasury.points.length) {
    curveChart = queueLine(
      treasury.points.map((p) => ({ date: p.maturity, value: p.yield })),
      {
        height: 220,
        color: "#f5b53d",
        valueLabel: "Yield",
        tipFormat: (v) => num(v, 2) + "%",
        tickFormat: (v) => v.toFixed(1) + "%",
      }
    );
  }

  view.innerHTML = `
    <div class="view-head">
      <div>
        <h1 class="view-title">Market Overview</h1>
        <div class="view-sub">Indices, rates, FX and macro · generated ${esc(fmtDateTime(d.generated_at))}</div>
      </div>
      <div class="view-actions">
        <button class="btn" id="market-refresh">Refresh</button>
      </div>
    </div>
    ${notice("<b>Index values are end-of-day observations</b> from FRED, not real-time quotes. FRED aggregates third-party series; source and series id are preserved.", "info")}

    <div class="grid auto-220">${indices.map(indexCard).join("") || `<div class="panel"><div class="panel-body muted">No index data returned.</div></div>`}</div>

    <div class="grid cols-2" style="margin-top:12px">
      <div class="panel">
        <div class="panel-head"><span class="panel-title">Treasury yield curve <span class="accent">· ${esc(treasury?.as_of || "")}</span></span>${dcBadge("eod")}</div>
        <div class="panel-body">${curveChart || `<div class="muted small">${esc(treasury?.status?.reason || "Yield curve unavailable.")}</div>`}</div>
        ${treasury && treasury.points ? `<div class="table-wrap"><table class="data"><thead><tr><th>Maturity</th><th class="num">Yield</th><th class="num">Δ bps</th></tr></thead><tbody>
          ${treasury.points.map((p) => `<tr><td>${esc(p.maturity)}</td><td class="num">${num(p.yield, 2)}%</td><td class="num ${dirClass(treasury.change_bps?.[p.maturity])}">${treasury.change_bps && treasury.change_bps[p.maturity] !== undefined ? signed(treasury.change_bps[p.maturity], 1) : "—"}</td></tr>`).join("")}
        </tbody></table></div>` : ""}
        <div class="panel-note">Official U.S. Treasury daily par yield curve. End-of-day, not real-time.</div>
      </div>
      <div class="panel">
        <div class="panel-head"><span class="panel-title">Policy &amp; market rates</span>${dcBadge("eod")}</div>
        ${seriesTable(rates)}
        <div class="panel-note">FRED series are EOD or historical. Not tradeable real-time quotes.</div>
      </div>
    </div>

    <div class="grid cols-2" style="margin-top:12px">
      <div class="panel">
        <div class="panel-head"><span class="panel-title">FX — ECB reference rates</span>${dcBadge("eod")}</div>
        <div class="panel-body">
          ${d.fx_spot && d.fx_spot.rates ? `<div class="grid auto-220">${Object.entries(d.fx_spot.rates).map(([k, v]) => `<div class="metric"><div class="metric-label">USD/${esc(k)}</div><div class="metric-value">${num(v, 4)}</div><div class="metric-sub">${esc(d.fx_spot.date || "")}</div></div>`).join("")}</div>` : `<div class="muted small">${esc(d.fx_spot?.reason || "FX spot unavailable.")}</div>`}
        </div>
        ${seriesTable(fx)}
        <div class="panel-note">Daily ECB reference rates via Frankfurter. Not live FX.</div>
      </div>
      <div class="panel">
        <div class="panel-head"><span class="panel-title">Global macro</span>${dcBadge("historical")}</div>
        <div class="grid auto-300" style="padding:10px">${macro.slice(0, 6).map((s) => seriesCard(s, { height: 84 })).join("") || '<div class="muted small" style="padding:8px">No macro series returned.</div>'}</div>
      </div>
    </div>

    <div class="grid cols-3" style="margin-top:12px">
      ${unavailablePanel("Gainers / losers / most active", d.movers)}
      ${unavailablePanel("Sector performance", d.sectors)}
      ${unavailablePanel("Market breadth", d.breadth)}
    </div>

    <div class="grid cols-2" style="margin-top:12px">
      <div class="panel">
        <div class="panel-head"><span class="panel-title">Market news</span><span class="tag">headlines only</span></div>
        ${newsList(d.news, { limit: 12 })}
        <div class="panel-note">Headlines and short summaries only. Full articles remain with the publisher.</div>
      </div>
      <div class="panel">
        <div class="panel-head"><span class="panel-title">Economic calendar</span><span class="tag">unavailable</span></div>
        <div class="panel-body"><div class="unavailable-reason">${esc(d.calendar?.reason || "No reliable keyless calendar source.")}</div></div>
        <div class="panel-note">${(d.notes || []).map(esc).join("<br>")}</div>
      </div>
    </div>
  `;
  flushCharts();
  $("#market-refresh").onclick = () => renderMarket();
}

/* --------------------------------------------------------------------- NEWS */
function newsList(items, opts = {}) {
  const list = (items || []).slice(0, opts.limit || 40);
  if (!list.length) return `<div class="panel-body muted small">No items in the current feed window.</div>`;
  return `<div class="news-list">${list.map((n) => `
    <div class="news-item">
      <div class="news-time" title="${esc(n.published_at || "")}">${esc(timeAgo(n.published_at))}</div>
      <div class="news-main">
        <a class="news-title" href="${esc(n.url)}" target="_blank" rel="noopener noreferrer">${esc(n.title)}</a>
        ${n.summary ? `<div class="news-summary">${esc(n.summary)}</div>` : ""}
        <div class="news-source">${esc(n.source)}${n.category ? " · " + esc(n.category) : ""}</div>
      </div>
    </div>`).join("")}</div>`;
}

async function renderNews(query = "", category = "") {
  const view = $("#view");
  view.innerHTML = loading("Loading headlines…");
  let d;
  try {
    const params = new URLSearchParams({ limit: "120" });
    if (query) params.set("q", query);
    if (category) params.set("category", category);
    d = await api.get("/api/v1/news?" + params.toString());
  } catch (err) {
    view.innerHTML = errorPanel(err);
    return;
  }
  const cats = ["", "markets", "regulatory", "central_banks"];
  view.innerHTML = `
    <div class="view-head">
      <div><h1 class="view-title">Financial News</h1>
        <div class="view-sub">${(d.news || []).length} items · headlines and short summaries only</div></div>
      <div class="view-actions">
        <input class="input" id="news-q" placeholder="Search headlines" value="${esc(query)}">
        <button class="btn" id="news-go">Search</button>
      </div>
    </div>
    <div class="panel">
      <div class="toolbar">
        <div class="pill-row">${cats.map((c) => `<button class="pill ${c === category ? "active" : ""}" data-cat="${c}">${c || "all"}</button>`).join("")}</div>
        <span class="muted small" style="margin-left:auto">${d.status && d.status.ok ? "live feeds" : esc(d.status?.reason || "")}</span>
      </div>
      ${newsList(d.news, { limit: 120 })}
      <div class="panel-note">Sources: ${esc((d.status && d.status.sources || ["rss_news"]).join(", "))}. Article text is never reproduced.</div>
    </div>`;
  flushCharts();
  $("#news-go").onclick = () => renderNews($("#news-q").value.trim(), category);
  $("#news-q").addEventListener("keydown", (e) => { if (e.key === "Enter") renderNews($("#news-q").value.trim(), category); });
  $$(".pill").forEach((el) => { el.onclick = () => renderNews(query, el.dataset.cat); });
}

/* --------------------------------------------------------------------- ECON */
async function renderEcon() {
  const view = $("#view");
  view.innerHTML = loading("Loading economic dashboard…");
  let d;
  try {
    d = await api.get("/api/v1/economics/dashboard");
  } catch (err) {
    view.innerHTML = errorPanel(err);
    return;
  }
  const macro = d.macro || [];
  const rates = d.rates || [];
  const labour = d.labour || [];
  const global = d.global || [];
  const international = d.international || [];
  const curve = d.yield_curve;
  const fredCatalog = (d.catalogs && d.catalogs.fred) || [];

  let curveChart = "";
  if (curve && curve.points && curve.points.length) {
    curveChart = queueLine(curve.points.map((p) => ({ date: p.maturity, value: p.yield })), {
      height: 230, color: "#f5b53d", valueLabel: "Yield",
      tipFormat: (v) => num(v, 2) + "%", tickFormat: (v) => v.toFixed(1) + "%",
    });
  }

  view.innerHTML = `
    <div class="view-head">
      <div><h1 class="view-title">Economic Dashboard</h1>
        <div class="view-sub">Macro, labour, rates and global comparisons · generated ${esc(fmtDateTime(d.generated_at))}</div></div>
      <div class="view-actions"><button class="btn" id="econ-refresh">Refresh</button></div>
    </div>
    ${notice("All macro series are <b>historical or end-of-day</b>. Frequency and units come from the source and are shown on each card.", "info")}

    <div class="grid cols-2">
      <div class="panel">
        <div class="panel-head"><span class="panel-title">Treasury yield curve · ${esc(curve?.as_of || "")}</span>${dcBadge("eod")}</div>
        <div class="panel-body">${curveChart || `<div class="muted small">${esc(curve?.status?.reason || "Unavailable.")}</div>`}</div>
        <div class="panel-note">Official U.S. Treasury daily par yield curve.</div>
      </div>
      <div class="panel">
        <div class="panel-head"><span class="panel-title">Series explorer</span><span class="tag">on demand</span></div>
        <div class="panel-body">
          <div class="form-row">
            <div class="field grow"><label>FRED series</label>
              <select class="select" id="series-select" style="min-width:260px">
                ${fredCatalog.map((s) => `<option value="${esc(s.id)}">${esc(s.id)} — ${esc(s.name)}</option>`).join("")}
              </select>
            </div>
            <button class="btn primary" id="series-load">Load</button>
          </div>
          <div id="series-explorer" style="margin-top:10px"><div class="muted small">Select a series to chart it.</div></div>
        </div>
        <div class="panel-note">${fredCatalog.length} curated FRED series. JSON API keys are not required for CSV access.</div>
      </div>
    </div>

    <h2 class="view-title" style="font-size:12px;margin:18px 0 8px;color:var(--text2)">United States — FRED</h2>
    <div class="grid auto-300">${macro.map((s) => seriesCard(s)).join("") || '<div class="muted small">No series.</div>'}</div>

    <h2 class="view-title" style="font-size:12px;margin:18px 0 8px;color:var(--text2)">Labour — BLS</h2>
    <div class="grid auto-300">${labour.map((s) => seriesCard(s)).join("") || '<div class="muted small">No series.</div>'}</div>

    <h2 class="view-title" style="font-size:12px;margin:18px 0 8px;color:var(--text2)">Rates</h2>
    <div class="panel">${seriesTable(rates)}</div>

    <h2 class="view-title" style="font-size:12px;margin:18px 0 8px;color:var(--text2)">Global comparison</h2>
    <div class="grid cols-2">
      <div class="panel">
        <div class="panel-head"><span class="panel-title">World Bank — growth &amp; inflation</span>${dcBadge("historical")}</div>
        ${globalTable(global)}
      </div>
      <div class="panel">
        <div class="panel-head"><span class="panel-title">IMF / ECB</span>${dcBadge("historical")}</div>
        ${globalTable(international)}
      </div>
    </div>
    <div class="panel-note" style="margin-top:8px">Attribution is retained per series: World Bank (CC BY 4.0 generally), DBnomics/IMF, and ECB. Verify upstream terms before redistribution.</div>
  `;
  flushCharts();

  $("#econ-refresh").onclick = () => renderEcon();
  $("#series-load").onclick = async () => {
    const id = $("#series-select").value;
    const box = $("#series-explorer");
    box.innerHTML = loading("Loading " + id + "…");
    try {
      const s = await api.get(`/api/v1/economics/series?provider=fred&id=${encodeURIComponent(id)}&limit=400`);
      const pts = (s.points || []).map((p) => ({ date: p.date, value: p.value }));
      const { last, delta } = seriesLast(s);
      box.innerHTML = `<div class="series-value">${last ? num(last.value, 2) : "—"}<span class="unit">${esc(s.units || "")}</span></div>
        <div class="series-delta ${dirClass(delta)}">${delta === null ? "" : signed(delta, 2)} <span class="muted">· ${esc(last?.date || "")}</span></div>
        <div id="explorer-chart" style="height:240px"></div>
        <div class="panel-note">${esc(s.source || "")} ${dcBadge(s.data_class)}</div>`;
      lineChart($("#explorer-chart"), pts, { height: 240, color: "#f5b53d", tipFormat: (v) => num(v, 2) });
    } catch (err) {
      box.innerHTML = `<div class="notice error">${esc(err.message)}</div>`;
    }
  };
}

function globalTable(seriesList) {
  if (!seriesList || !seriesList.length) return `<div class="panel-body muted small">No series returned.</div>`;
  return `<div class="table-wrap"><table class="data">
    <thead><tr><th>Series</th><th class="num">Latest</th><th>Period</th></tr></thead>
    <tbody>${seriesList.slice(0, 24).map((s) => {
      const { last } = seriesLast(s);
      return `<tr><td class="wrap">${esc(s.name)}<div class="sub">${esc(s.source || "")}</div></td>
        <td class="num">${last ? num(last.value, 2) : "—"} <span class="sub">${esc(s.units || "")}</span></td>
        <td>${esc(last?.date || "—")}</td></tr>`;
    }).join("")}</tbody></table></div>`;
}

/* ------------------------------------------------------------------- SCREEN */
async function renderScreener(params = {}) {
  const view = $("#view");
  const q = params.q || "";
  const exchange = params.exchange || "";
  const etf = params.etf ?? "";
  const sort = params.sort || "symbol";
  const direction = params.direction || "asc";
  const offset = params.offset || 0;
  const limit = params.limit || 50;
  view.innerHTML = loading("Loading symbol directory…");
  let d;
  try {
    const qs = new URLSearchParams({ sort, direction, limit: String(limit), offset: String(offset) });
    if (q) qs.set("q", q);
    if (exchange) qs.set("exchange", exchange);
    if (etf !== "") qs.set("etf", String(etf));
    d = await api.get("/api/v1/screener?" + qs.toString());
  } catch (err) {
    view.innerHTML = errorPanel(err);
    return;
  }
  const rows = d.results || [];
  const total = d.total || 0;
  const page = Math.floor(offset / limit) + 1;
  const pages = Math.max(1, Math.ceil(total / limit));

  view.innerHTML = `
    <div class="view-head">
      <div><h1 class="view-title">Stock Screener</h1>
        <div class="view-sub">${total.toLocaleString()} securities in the Nasdaq Trader symbol directory</div></div>
      <div class="view-actions"><button class="btn" id="save-screen">Save criteria</button></div>
    </div>
    ${notice("This screener filters <b>reference data</b> (listing directory). Price, volume, market-cap, valuation and performance filters require an optional price provider and are not applied. " + (d.unavailable_filters || []).join(", ") + ".", "warn")}
    <div class="panel">
      <div class="toolbar">
        <div class="field grow"><label>Search</label><input class="input" id="scr-q" value="${esc(q)}" placeholder="ticker or company name"></div>
        <div class="field"><label>Exchange</label>
          <select class="select" id="scr-exchange">
            <option value="">all</option>
            ${["NASDAQ", "NYSE", "NYSE American", "NYSE Arca", "Cboe BZX", "IEX"].map((x) => `<option ${x === exchange ? "selected" : ""}>${x}</option>`).join("")}
          </select>
        </div>
        <div class="field"><label>Type</label>
          <select class="select" id="scr-etf">
            <option value="" ${etf === "" ? "selected" : ""}>all</option>
            <option value="false" ${etf === "false" ? "selected" : ""}>stocks</option>
            <option value="true" ${etf === "true" ? "selected" : ""}>ETFs</option>
          </select>
        </div>
        <div class="field"><label>Sort</label>
          <select class="select" id="scr-sort">
            ${["symbol", "name", "exchange", "etf"].map((x) => `<option ${x === sort ? "selected" : ""}>${x}</option>`).join("")}
          </select>
        </div>
        <div class="field"><label>Direction</label>
          <select class="select" id="scr-dir">
            <option value="asc" ${direction === "asc" ? "selected" : ""}>asc</option>
            <option value="desc" ${direction === "desc" ? "selected" : ""}>desc</option>
          </select>
        </div>
        <button class="btn primary" id="scr-apply">Apply</button>
      </div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>Symbol</th><th>Security</th><th>Exchange</th><th>Type</th><th>Test</th></tr></thead>
        <tbody>${rows.map((r) => `<tr>
          <td><span class="ticker" data-sym="${esc(r.symbol)}">${esc(r.symbol)}</span></td>
          <td class="wrap">${esc(r.name)}</td>
          <td>${esc(r.exchange || "")}</td>
          <td>${r.etf ? "ETF" : "stock"}</td>
          <td>${r.test_issue ? '<span class="tag">test</span>' : ""}</td>
        </tr>`).join("") || `<tr><td colspan="5" class="muted">No matches.</td></tr>`}</tbody>
      </table></div>
      <div class="toolbar" style="border-top:1px solid var(--border);border-bottom:0;justify-content:space-between">
        <span class="muted small">Page ${page} of ${pages} · offset ${offset}</span>
        <div class="btn-row">
          <button class="btn" id="scr-prev" ${offset <= 0 ? "disabled" : ""}>Prev</button>
          <button class="btn" id="scr-next" ${offset + limit >= total ? "disabled" : ""}>Next</button>
        </div>
      </div>
      <div class="panel-note">${(d.notes || []).map(esc).join("<br>")}</div>
    </div>
    <div class="panel" style="margin-top:12px">
      <div class="panel-head"><span class="panel-title">Saved screens</span></div>
      <div id="saved-screens" class="panel-body muted small">Loading…</div>
    </div>`;
  flushCharts();

  const collect = () => ({
    q: $("#scr-q").value.trim(),
    exchange: $("#scr-exchange").value,
    etf: $("#scr-etf").value,
    sort: $("#scr-sort").value,
    direction: $("#scr-dir").value,
    limit,
    offset: 0,
  });
  $("#scr-apply").onclick = () => renderScreener(collect());
  $("#scr-q").addEventListener("keydown", (e) => { if (e.key === "Enter") renderScreener(collect()); });
  $("#scr-prev").onclick = () => renderScreener({ ...params, offset: Math.max(0, offset - limit) });
  $("#scr-next").onclick = () => renderScreener({ ...params, offset: offset + limit });
  $$(".ticker").forEach((el) => { el.onclick = () => navigate(el.dataset.sym); });

  $("#save-screen").onclick = () => {
    openModal({
      title: "Save screener criteria",
      body: `<div class="field"><label>Name</label><input class="input" id="screen-name" placeholder="My screen"></div>
        <div class="muted small">Criteria: ${esc(JSON.stringify(collect()))}</div>
        <div class="btn-row"><button class="btn primary" id="screen-save-go">Save</button></div>`,
      onMount(root) {
        $("#screen-save-go", root).onclick = async () => {
          const name = $("#screen-name", root).value.trim();
          if (!name) return toast("Enter a name", "error");
          try {
            await api.post("/api/v1/screener/saved", { name, criteria: collect() });
            closeModal(); toast("Screen saved"); renderScreener(params);
          } catch (err) { toast(err.message, "error"); }
        };
      },
    });
  };

  loadSavedScreens();
}

async function loadSavedScreens() {
  const box = $("#saved-screens");
  if (!box) return;
  try {
    const d = await api.get("/api/v1/screener/saved");
    const rows = d.screens || [];
    if (!rows.length) { box.innerHTML = '<span class="muted">No saved screens yet.</span>'; return; }
    box.innerHTML = `<div class="table-wrap"><table class="data"><thead><tr><th>Name</th><th>Criteria</th><th>Created</th><th></th></tr></thead><tbody>
      ${rows.map((r) => `<tr><td>${esc(r.name)}</td><td class="wrap sub">${esc(JSON.stringify(r.criteria))}</td><td>${esc(fmtDateTime(r.created_at))}</td>
      <td><button class="btn small danger" data-del-screen="${r.id}">Delete</button></td></tr>`).join("")}
    </tbody></table></div>`;
    $$("[data-del-screen]").forEach((el) => {
      el.onclick = async () => {
        try { await api.del(`/api/v1/screener/saved/${el.dataset.delScreen}`); loadSavedScreens(); }
        catch (err) { toast(err.message, "error"); }
      };
    });
  } catch (err) {
    box.innerHTML = `<span class="muted">${esc(err.message)}</span>`;
  }
}

/* ------------------------------------------------------------------ COMPARE */
function ratioOf(stock, key) {
  const list = stock?.ratios?.ratios || [];
  const found = list.find((r) => r.key === key);
  return found && found.value ? found.value : null;
}

function statementValue(stock, statementName, lineKey) {
  const statements = stock?.financials?.annual || [];
  const st = statements.find((s) => s.name === statementName);
  if (!st) return null;
  const line = st.lines.find((l) => l.key === lineKey);
  if (!line || !line.values.length) return null;
  return line.values[0];
}

function compareValue(field, opts = {}) {
  if (!field || field.available === false || field.value === null || field.value === undefined) return '<span class="na">n/a</span>';
  return esc(fmtField(field));
}

async function renderCompare(symbols = "AAPL,MSFT") {
  const view = $("#view");
  view.innerHTML = loading("Loading comparison…");
  let d;
  try {
    d = await api.get(`/api/v1/stocks/compare?symbols=${encodeURIComponent(symbols)}&period=1y`);
  } catch (err) {
    view.innerHTML = errorPanel(err);
    return;
  }
  const companies = d.companies || [];
  const rows = [
    ["Company", (s) => esc(s.profile?.name?.value || s.symbol)],
    ["Exchange", (s) => esc(s.profile?.exchange?.value || "—")],
    ["Sector", (s) => esc(s.profile?.sector?.value || "—")],
    ["Price", (s) => compareValue(s.quote?.price)],
    ["Market cap", (s) => compareValue(s.quote?.market_cap)],
    ["Revenue", (s) => { const v = statementValue(s, "Income statement", "revenue"); return v ? "$" + compact(v.value) : '<span class="na">n/a</span>'; }],
    ["Net income", (s) => { const v = statementValue(s, "Income statement", "net_income"); return v ? "$" + compact(v.value) : '<span class="na">n/a</span>'; }],
    ["Gross margin", (s) => compareValue(ratioOf(s, "gross_margin"))],
    ["Net margin", (s) => compareValue(ratioOf(s, "net_margin"))],
    ["Return on equity", (s) => compareValue(ratioOf(s, "return_on_equity"))],
    ["Debt / equity", (s) => compareValue(ratioOf(s, "debt_to_equity"))],
    ["Current ratio", (s) => compareValue(ratioOf(s, "current_ratio"))],
    ["Revenue growth", (s) => compareValue(ratioOf(s, "revenue_growth"))],
    ["EPS (diluted)", (s) => compareValue(ratioOf(s, "eps_diluted"))],
    ["P/E", (s) => compareValue(ratioOf(s, "pe_ratio"))],
  ];
  const cards = companies.map((s) => {
    const hist = (s.history?.bars || []).map((b) => b.close);
    return `<div class="panel">
      <div class="panel-head"><span class="panel-title"><span class="accent">${esc(s.symbol)}</span> · ${esc(s.profile?.name?.value || "")}</span></div>
      <div class="panel-body">
        <div class="series-value">${s.quote?.price?.available ? "$" + num(s.quote.price.value, 2) : '<span class="na">price n/a</span>'}</div>
        <div style="height:52px">${sparklineSVG(hist, { width: 260, height: 52 })}</div>
      </div>
    </div>`;
  }).join("");

  view.innerHTML = `
    <div class="view-head">
      <div><h1 class="view-title">Company Comparison</h1><div class="view-sub">Side-by-side fundamentals from SEC XBRL · up to 8 symbols</div></div>
    </div>
    <div class="panel" style="margin-bottom:12px">
      <div class="toolbar">
        <div class="field grow"><label>Symbols</label><input class="input" id="cmp-symbols" value="${esc(symbols)}" placeholder="AAPL,MSFT,NVDA"></div>
        <button class="btn primary" id="cmp-go">Compare</button>
      </div>
    </div>
    ${companies.length ? `<div class="grid auto-300" style="margin-bottom:12px">${cards}</div>` : ""}
    <div class="panel">
      <div class="panel-head"><span class="panel-title">Fundamentals</span>${dcBadge("regulatory")} ${dcBadge("derived")}</div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>Metric</th>${companies.map((s) => `<th class="num"><span class="ticker" data-sym="${esc(s.symbol)}">${esc(s.symbol)}</span></th>`).join("")}</tr></thead>
        <tbody>${rows.map(([label, fn]) => `<tr><td>${esc(label)}</td>${companies.map((s) => `<td class="num">${fn(s)}</td>`).join("")}</tr>`).join("")}</tbody>
      </table></div>
      <div class="panel-note">Price-dependent metrics are n/a unless an optional price provider is configured. Ratios are derived from reported XBRL facts; see each company page for formulas and provenance.</div>
    </div>`;
  flushCharts();
  $("#cmp-go").onclick = () => renderCompare($("#cmp-symbols").value.trim() || "AAPL,MSFT");
  $("#cmp-symbols").addEventListener("keydown", (e) => { if (e.key === "Enter") $("#cmp-go").click(); });
  $$(".ticker").forEach((el) => { el.onclick = () => navigate(el.dataset.sym); });
}

/* ---------------------------------------------------------------- PORTFOLIO */
async function renderPortfolio() {
  const view = $("#view");
  view.innerHTML = loading("Loading portfolios…");
  let d;
  try {
    d = await api.get("/api/v1/portfolio");
  } catch (err) {
    view.innerHTML = errorPanel(err);
    return;
  }
  const list = d.portfolios || [];
  if (!selectedPortfolio && list.length) selectedPortfolio = list[0].id;
  if (selectedPortfolio && !list.some((p) => p.id === selectedPortfolio)) selectedPortfolio = list[0]?.id || null;

  view.innerHTML = `
    <div class="view-head">
      <div><h1 class="view-title">Portfolio</h1><div class="view-sub">Local SQLite only · nothing is transmitted externally</div></div>
      <div class="view-actions">
        ${list.length ? `<select class="select" id="pf-select">${list.map((p) => `<option value="${p.id}" ${p.id === selectedPortfolio ? "selected" : ""}>${esc(p.name)}</option>`).join("")}</select>` : ""}
      </div>
    </div>
    <div class="panel" style="margin-bottom:12px">
      <div class="panel-head"><span class="panel-title">New portfolio</span></div>
      <div class="panel-body">
        <form class="form-row" id="pf-create">
          <div class="field grow"><label>Name</label><input class="input" name="name" placeholder="Core holdings" required></div>
          <div class="field"><label>Currency</label><input class="input" name="currency" value="USD" maxlength="3" style="width:80px"></div>
          <button class="btn primary">Create</button>
        </form>
      </div>
    </div>
    <div id="pf-detail">${selectedPortfolio ? loading("Valuing positions…") : '<div class="panel"><div class="panel-body muted">Create a portfolio to begin. Transactions are stored locally in SQLite.</div></div>'}</div>`;
  flushCharts();

  const sel = $("#pf-select");
  if (sel) sel.onchange = () => { selectedPortfolio = Number(sel.value); renderPortfolio(); };

  $("#pf-create").onsubmit = async (ev) => {
    ev.preventDefault();
    const form = ev.target;
    try {
      const created = await api.post("/api/v1/portfolio", {
        name: form.name.value.trim(),
        currency: (form.currency.value || "USD").toUpperCase(),
      });
      selectedPortfolio = created.id;
      toast("Portfolio created");
      renderPortfolio();
    } catch (err) { toast(err.message, "error"); }
  };

  if (selectedPortfolio) await renderPortfolioDetail(selectedPortfolio);
}

async function renderPortfolioDetail(pid) {
  const box = $("#pf-detail");
  if (!box) return;
  let d, tx;
  try {
    [d, tx] = await Promise.all([
      api.get(`/api/v1/portfolio/${pid}`),
      api.get(`/api/v1/portfolio/${pid}/transactions`),
    ]);
  } catch (err) {
    box.innerHTML = errorPanel(err);
    return;
  }
  const s = d.summary || {};
  const positions = (d.positions || []).filter((p) => p.quantity);
  const transactions = tx.transactions || [];
  const today = new Date().toISOString().slice(0, 10);

  box.innerHTML = `
    ${!s.valuation_complete ? notice("Valuation is partial: " + esc(d.status?.reason || "some positions have no available quote.") + " Configure <code>FINNHUB_API_KEY</code>, <code>TWELVEDATA_API_KEY</code> or <code>ALPHAVANTAGE_API_KEY</code> for quotes.", "warn") : ""}
    <div class="grid auto-220" style="margin-bottom:12px">
      <div class="metric"><div class="metric-label">Cost basis</div><div class="metric-value">$${compact(s.cost_basis || 0)}</div><div class="metric-sub">${esc(d.currency)}</div></div>
      <div class="metric"><div class="metric-label">Market value</div><div class="metric-value">${s.market_value ? "$" + compact(s.market_value) : '<span class="na">n/a</span>'}</div><div class="metric-sub">${s.valuation_complete ? "complete" : "partial"}</div></div>
      <div class="metric ${s.unrealized_pnl === null ? "na" : ""}"><div class="metric-label">Unrealised P&amp;L</div><div class="metric-value ${dirClass(s.unrealized_pnl)}">${s.unrealized_pnl === null ? "n/a" : (s.unrealized_pnl >= 0 ? "+" : "") + "$" + compact(s.unrealized_pnl)}</div><div class="metric-sub">${s.unrealized_pct === null ? "requires quotes" : signed(s.unrealized_pct * 100) + "%"}</div></div>
      <div class="metric"><div class="metric-label">Realised P&amp;L</div><div class="metric-value ${dirClass(s.realized_pnl)}">${(s.realized_pnl >= 0 ? "+" : "") + "$" + compact(s.realized_pnl || 0)}</div><div class="metric-sub">dividends $${compact(s.dividends || 0)}</div></div>
    </div>

    <div class="panel" style="margin-bottom:12px">
      <div class="panel-head"><span class="panel-title">Positions</span><span class="muted small">${positions.length} open</span></div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>Symbol</th><th class="num">Qty</th><th class="num">Avg cost</th><th class="num">Cost basis</th><th class="num">Last</th><th class="num">Market value</th><th class="num">Unrealised</th><th class="num">Weight</th><th>Data</th></tr></thead>
        <tbody>${positions.map((p) => `<tr>
          <td><span class="ticker" data-sym="${esc(p.symbol)}">${esc(p.symbol)}</span></td>
          <td class="num">${num(p.quantity, 4)}</td>
          <td class="num">$${num(p.avg_cost, 2)}</td>
          <td class="num">$${compact(p.cost_basis)}</td>
          <td class="num">${p.last_price === null ? '<span class="na">n/a</span>' : "$" + num(p.last_price, 2)}</td>
          <td class="num">${p.market_value === null ? '<span class="na">n/a</span>' : "$" + compact(p.market_value)}</td>
          <td class="num ${dirClass(p.unrealized_pnl)}">${p.unrealized_pnl === null ? '<span class="na">n/a</span>' : (p.unrealized_pnl >= 0 ? "+" : "") + "$" + compact(p.unrealized_pnl)}</td>
          <td class="num">${p.allocation === null ? "—" : (p.allocation * 100).toFixed(1) + "%"}</td>
          <td class="sub">${esc(p.source || "")} ${dcBadge(p.data_class)}</td>
        </tr>`).join("") || `<tr><td colspan="9" class="muted">No open positions. Add a transaction below.</td></tr>`}</tbody>
      </table></div>
      ${positions.some((p) => p.reason) ? `<div class="panel-note">${positions.filter((p) => p.reason).map((p) => esc(p.symbol + ": " + p.reason)).join("<br>")}</div>` : ""}
    </div>

    <div class="grid cols-2">
      <div class="panel">
        <div class="panel-head"><span class="panel-title">Add transaction</span></div>
        <div class="panel-body">
          <form id="tx-form" class="form-row">
            <div class="field"><label>Symbol</label><input class="input" name="symbol" placeholder="AAPL" required style="width:90px"></div>
            <div class="field"><label>Side</label><select class="select" name="side"><option>BUY</option><option>SELL</option><option>DIVIDEND</option></select></div>
            <div class="field"><label>Quantity</label><input class="input" name="quantity" type="number" step="any" min="0" required style="width:100px"></div>
            <div class="field"><label>Price</label><input class="input" name="price" type="number" step="any" min="0" required style="width:100px"></div>
            <div class="field"><label>Fees</label><input class="input" name="fees" type="number" step="any" min="0" value="0" style="width:80px"></div>
            <div class="field"><label>Trade date</label><input class="input" name="trade_date" type="date" value="${today}" required></div>
            <button class="btn primary">Add</button>
          </form>
          <div class="panel-note">DIVIDEND: quantity = shares, price = dividend per share. Accounting uses weighted average cost.</div>
        </div>
      </div>
      <div class="panel">
        <div class="panel-head"><span class="panel-title">Allocation</span></div>
        <div class="panel-body">
          ${(d.allocation || []).map((a) => `<div style="margin-bottom:8px">
            <div style="display:flex;justify-content:space-between" class="small"><span>${esc(a.symbol)}</span><span class="muted">${a.weight === null ? "—" : (a.weight * 100).toFixed(1) + "%"}</span></div>
            <div style="height:6px;background:#0a1118;border-radius:3px;overflow:hidden;margin-top:3px"><div style="height:100%;width:${a.weight === null ? 0 : Math.min(100, a.weight * 100)}%;background:linear-gradient(90deg,#2c6e91,#4cc2ff)"></div></div>
          </div>`).join("") || '<div class="muted small">No allocation until positions have market values.</div>'}
        </div>
        <div class="panel-note">Benchmark comparison requires historical prices for every holding.</div>
      </div>
    </div>

    <div class="panel" style="margin-top:12px">
      <div class="panel-head"><span class="panel-title">Transactions</span></div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>Date</th><th>Symbol</th><th>Side</th><th class="num">Qty</th><th class="num">Price</th><th class="num">Fees</th><th>Note</th><th></th></tr></thead>
        <tbody>${transactions.map((t) => `<tr>
          <td>${esc(t.trade_date)}</td><td>${esc(t.symbol)}</td><td>${esc(t.side)}</td>
          <td class="num">${num(t.quantity, 4)}</td><td class="num">$${num(t.price, 2)}</td><td class="num">$${num(t.fees, 2)}</td>
          <td class="sub">${esc(t.note || "")}</td>
          <td><button class="btn small danger" data-del-tx="${t.id}">Delete</button></td>
        </tr>`).join("") || `<tr><td colspan="8" class="muted">No transactions.</td></tr>`}</tbody>
      </table></div>
    </div>`;

  $$(".ticker", box).forEach((el) => { el.onclick = () => navigate(el.dataset.sym); });
  $$("[data-del-tx]", box).forEach((el) => {
    el.onclick = async () => {
      try { await api.del(`/api/v1/portfolio/${pid}/transactions/${el.dataset.delTx}`); toast("Transaction deleted"); renderPortfolio(); }
      catch (err) { toast(err.message, "error"); }
    };
  });
  $("#tx-form").onsubmit = async (ev) => {
    ev.preventDefault();
    const f = ev.target;
    try {
      await api.post(`/api/v1/portfolio/${pid}/transactions`, {
        symbol: f.symbol.value.trim().toUpperCase(),
        side: f.side.value,
        quantity: Number(f.quantity.value),
        price: Number(f.price.value),
        fees: Number(f.fees.value || 0),
        trade_date: f.trade_date.value,
      });
      toast("Transaction added");
      renderPortfolio();
    } catch (err) { toast(err.message, "error"); }
  };
}

/* ------------------------------------------------------------- WATCH / ALERTS */
async function renderWatchlists() {
  const view = $("#view");
  view.innerHTML = loading("Loading watchlists…");
  let wl, al;
  try {
    [wl, al] = await Promise.all([api.get("/api/v1/watchlists"), api.get("/api/v1/alerts")]);
  } catch (err) {
    view.innerHTML = errorPanel(err);
    return;
  }
  const lists = wl.watchlists || [];
  const alerts = al.alerts || [];
  view.innerHTML = `
    <div class="view-head">
      <div><h1 class="view-title">Watchlists &amp; Alerts</h1><div class="view-sub">Local only · alerts evaluate on demand or in the background loop</div></div>
    </div>
    <div class="panel" style="margin-bottom:12px">
      <div class="panel-head"><span class="panel-title">New watchlist</span></div>
      <div class="panel-body">
        <form class="form-row" id="wl-create">
          <div class="field grow"><label>Name</label><input class="input" name="name" placeholder="Semis" required></div>
          <button class="btn primary">Create</button>
        </form>
      </div>
    </div>
    <div class="grid auto-380">
      ${lists.map((l) => `<div class="panel">
        <div class="panel-head">
          <span class="panel-title">${esc(l.name)}</span>
          <button class="btn small danger" data-del-wl="${l.id}">Delete list</button>
        </div>
        <div class="table-wrap"><table class="data"><thead><tr><th>Symbol</th><th>Note</th><th></th></tr></thead><tbody>
          ${(l.items || []).map((i) => `<tr><td><span class="ticker" data-sym="${esc(i.symbol)}">${esc(i.symbol)}</span></td><td class="sub">${esc(i.note || "")}</td>
            <td><button class="btn small" data-del-item="${l.id}:${esc(i.symbol)}">×</button></td></tr>`).join("") || `<tr><td colspan="3" class="muted">Empty.</td></tr>`}
        </tbody></table></div>
        <div class="panel-body">
          <form class="form-row" data-add-item="${l.id}">
            <div class="field grow"><label>Add symbol</label><input class="input" name="symbol" placeholder="NVDA" required></div>
            <button class="btn">Add</button>
          </form>
        </div>
      </div>`).join("") || `<div class="panel"><div class="panel-body muted">No watchlists yet.</div></div>`}
    </div>

    <div class="panel" style="margin-top:12px">
      <div class="panel-head"><span class="panel-title">Price alerts</span><button class="btn small" id="al-eval">Evaluate now</button></div>
      <div class="panel-body">
        <form class="form-row" id="al-create">
          <div class="field"><label>Symbol</label><input class="input" name="symbol" placeholder="AAPL" required style="width:90px"></div>
          <div class="field"><label>Kind</label><select class="select" name="kind"><option value="price">price</option><option value="change_percent">change %</option><option value="volume">volume</option></select></div>
          <div class="field"><label>Direction</label><select class="select" name="direction"><option value="above">above</option><option value="below">below</option></select></div>
          <div class="field"><label>Threshold</label><input class="input" name="threshold" type="number" step="any" required style="width:110px"></div>
          <button class="btn primary">Create alert</button>
        </form>
        <div class="panel-note">Alerts require an optional price provider. change % thresholds are expressed as a percentage (e.g. 2 = 2%).</div>
      </div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>Symbol</th><th>Kind</th><th>Direction</th><th class="num">Threshold</th><th class="num">Last</th><th>Active</th><th>Triggered</th><th></th></tr></thead>
        <tbody>${alerts.map((a) => `<tr>
          <td>${esc(a.symbol)}</td><td>${esc(a.kind)}</td><td>${esc(a.direction)}</td>
          <td class="num">${num(a.threshold, 2)}</td><td class="num">${a.last_value === null ? "—" : num(a.last_value, 2)}</td>
          <td>${a.active ? '<span class="tag">active</span>' : '<span class="tag">off</span>'}</td>
          <td>${a.triggered_at ? esc(fmtDateTime(a.triggered_at)) : "—"}</td>
          <td><button class="btn small danger" data-del-alert="${a.id}">Delete</button></td>
        </tr>`).join("") || `<tr><td colspan="8" class="muted">No alerts.</td></tr>`}</tbody>
      </table></div>
    </div>`;
  flushCharts();

  $("#wl-create").onsubmit = async (ev) => {
    ev.preventDefault();
    try { await api.post("/api/v1/watchlists", { name: ev.target.name.value.trim() }); toast("Watchlist created"); renderWatchlists(); }
    catch (err) { toast(err.message, "error"); }
  };
  $$("[data-del-wl]").forEach((el) => {
    el.onclick = async () => {
      try { await api.del(`/api/v1/watchlists/${el.dataset.delWl}`); renderWatchlists(); }
      catch (err) { toast(err.message, "error"); }
    };
  });
  $$("[data-del-item]").forEach((el) => {
    el.onclick = async () => {
      const [wid, sym] = el.dataset.delItem.split(":");
      try { await api.del(`/api/v1/watchlists/${wid}/items/${encodeURIComponent(sym)}`); renderWatchlists(); }
      catch (err) { toast(err.message, "error"); }
    };
  });
  $$("[data-add-item]").forEach((form) => {
    form.onsubmit = async (ev) => {
      ev.preventDefault();
      try {
        await api.post(`/api/v1/watchlists/${form.dataset.addItem}/items`, { symbol: form.symbol.value.trim().toUpperCase() });
        renderWatchlists();
      } catch (err) { toast(err.message, "error"); }
    };
  });
  $("#al-create").onsubmit = async (ev) => {
    ev.preventDefault();
    const f = ev.target;
    try {
      await api.post("/api/v1/alerts", {
        symbol: f.symbol.value.trim().toUpperCase(),
        kind: f.kind.value,
        direction: f.direction.value,
        threshold: Number(f.threshold.value),
      });
      toast("Alert created"); renderWatchlists();
    } catch (err) { toast(err.message, "error"); }
  };
  $("#al-eval").onclick = async () => {
    try {
      const r = await api.post("/api/v1/alerts/evaluate", {});
      toast(r.available ? `Evaluated ${r.evaluated}, triggered ${r.triggered.length}` : r.reason, r.available ? "" : "error");
      renderWatchlists();
    } catch (err) { toast(err.message, "error"); }
  };
  $$("[data-del-alert]").forEach((el) => {
    el.onclick = async () => {
      try { await api.del(`/api/v1/alerts/${el.dataset.delAlert}`); renderWatchlists(); }
      catch (err) { toast(err.message, "error"); }
    };
  });
  $$(".ticker").forEach((el) => { el.onclick = () => navigate(el.dataset.sym); });
}

/* ------------------------------------------------------------------ SOURCES */
async function renderSources() {
  const view = $("#view");
  view.innerHTML = loading("Loading source registry…");
  let sources, status;
  try {
    [sources, status] = await Promise.all([
      api.get("/api/v1/sources"),
      api.get("/api/v1/sources/status"),
    ]);
  } catch (err) {
    view.innerHTML = errorPanel(err);
    return;
  }
  const list = sources.sources || [];
  const health = status.sources || [];
  const healthById = Object.fromEntries(health.map((h) => [h.id, h]));
  const cache = status.cache || {};

  view.innerHTML = `
    <div class="view-head">
      <div><h1 class="view-title">Source Registry</h1>
        <div class="view-sub">Only enabled and verified sources are used · public reachability is not a licence</div></div>
    </div>
    ${notice("<b>Policy:</b> PROHIBITED and UNVERIFIED sources are forced disabled at startup. The registry is research, not legal advice. Review terms before redistribution.", "info")}
    <div class="panel">
      <div class="panel-head"><span class="panel-title">Registered sources</span><span class="muted small">${list.length} entries</span></div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>Source</th><th>Status</th><th>Enabled</th><th>Class</th><th>Auth</th><th>Rate limit</th><th>Refresh</th><th>Notes</th></tr></thead>
        <tbody>${list.map((s) => `<tr>
          <td><b>${esc(s.name)}</b><div class="sub">${esc(s.id)}${s.docs_url ? ` · <a href="${esc(s.docs_url)}" target="_blank" rel="noopener">docs</a>` : ""}</div></td>
          <td><span class="tag">${esc(s.status)}</span></td>
          <td>${s.enabled ? '<span class="up">yes</span>' : '<span class="muted">no</span>'}</td>
          <td>${dcBadge(s.data_class)}</td>
          <td class="sub">${s.auth_required ? esc(s.env_key || "key") : "none"}</td>
          <td class="sub">${s.rate_limit ? `${esc(s.rate_limit.requests)}/${esc(s.rate_limit.per_seconds)}s` : "—"}</td>
          <td class="sub">${s.refresh_seconds ? esc(s.refresh_seconds) + "s" : "—"}</td>
          <td class="wrap sub">${esc(s.notes || "")}</td>
        </tr>`).join("")}</tbody>
      </table></div>
    </div>

    <div class="grid cols-2" style="margin-top:12px">
      <div class="panel">
        <div class="panel-head"><span class="panel-title">Provider health</span></div>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>Provider</th><th>Last OK</th><th>Last error</th><th class="num">OK</th><th class="num">Err</th></tr></thead>
          <tbody>${health.map((h) => `<tr>
            <td>${esc(h.id)}<div class="sub">${h.enabled ? "enabled" : "disabled"}</div></td>
            <td class="sub">${h.last_ok ? esc(fmtDateTime(h.last_ok)) : "—"}</td>
            <td class="wrap sub">${h.last_error ? esc(h.last_error) : "—"}</td>
            <td class="num">${h.success_count}</td><td class="num ${h.error_count ? "down" : ""}">${h.error_count}</td>
          </tr>`).join("")}</tbody>
        </table></div>
      </div>
      <div class="panel">
        <div class="panel-head"><span class="panel-title">Cache</span><span class="muted small">${cache.entries || 0} entries</span></div>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>Provider</th><th class="num">Entries</th></tr></thead>
          <tbody>${(cache.by_provider || []).map((r) => `<tr><td>${esc(r.provider)}</td><td class="num">${r.n}</td></tr>`).join("") || `<tr><td colspan="2" class="muted">Cache is empty.</td></tr>`}</tbody>
        </table></div>
        <div class="panel-body">
          <div class="btn-row">
            <button class="btn" id="cache-clear-all">Clear all cache</button>
            <span class="muted small">Price provider: ${esc(status.price_provider || "none")}</span>
          </div>
        </div>
        <div class="panel-note">Cache is SQLite-backed with per-category TTLs and stale-while-error fallback.</div>
      </div>
    </div>`;
  flushCharts();

  $("#cache-clear-all").onclick = async () => {
    try { const r = await api.post("/api/v1/cache/clear", {}); toast(`Cleared ${r.cleared} cache entries`); renderSources(); }
    catch (err) { toast(err.message, "error"); }
  };
}

/* --------------------------------------------------------------------- HELP */
async function renderHelp() {
  const view = $("#view");
  view.innerHTML = `
    <div class="view-head"><div><h1 class="view-title">Help</h1><div class="view-sub">Command-driven, keyboard-first</div></div></div>
    <div class="grid cols-2">
      <div class="panel">
        <div class="panel-head"><span class="panel-title">Commands</span></div>
        <div class="table-wrap"><table class="data"><thead><tr><th>Command</th><th>Action</th></tr></thead><tbody>
          <tr><td>AAPL</td><td>Open company research for any ticker</td></tr>
          <tr><td>MARKET</td><td>Indices, rates, FX, macro and news</td></tr>
          <tr><td>NEWS</td><td>Unified financial headlines</td></tr>
          <tr><td>ECON</td><td>Economic dashboard and series explorer</td></tr>
          <tr><td>SCREEN</td><td>Symbol-directory screener</td></tr>
          <tr><td>COMPARE</td><td>Side-by-side company fundamentals</td></tr>
          <tr><td>PORT</td><td>Local portfolio manager</td></tr>
          <tr><td>WATCH</td><td>Watchlists and local alerts</td></tr>
          <tr><td>SOURCES</td><td>Source registry and provider health</td></tr>
          <tr><td>HELP</td><td>This screen</td></tr>
        </tbody></table></div>
      </div>
      <div class="panel">
        <div class="panel-head"><span class="panel-title">Keys</span></div>
        <div class="table-wrap"><table class="data"><tbody>
          <tr><td><kbd>/</kbd></td><td>Focus command bar</td></tr>
          <tr><td><kbd>Alt</kbd> + <kbd>1</kbd>…<kbd>9</kbd></td><td>Jump to command</td></tr>
          <tr><td><kbd>Enter</kbd></td><td>Execute ticker or command</td></tr>
          <tr><td><kbd>Esc</kbd></td><td>Close modal / leave input</td></tr>
        </tbody></table></div>
        <div class="panel-body">
          <div class="panel-title" style="margin-bottom:6px">Data honesty</div>
          <p class="small muted" style="margin:0">Every value is labelled real-time, delayed, EOD, historical, regulatory, derived, estimated or unavailable. Missing fields are never fabricated. Default keyless sources do not include a real-time equity quote feed.</p>
        </div>
      </div>
    </div>
    <div class="panel" style="margin-top:12px">
      <div class="panel-head"><span class="panel-title">Optional price providers</span></div>
      <div class="panel-body small muted">
        Set one of <code>FINNHUB_API_KEY</code>, <code>TWELVEDATA_API_KEY</code> or <code>ALPHAVANTAGE_API_KEY</code> before starting the server to enable quotes, history, charting, portfolio valuation and alerts. Free tiers may be delayed; the UI never labels them real-time.
      </div>
    </div>`;
}

/* -------------------------------------------------------------------- STOCK */
async function renderSearch(query) {
  const view = $("#view");
  view.innerHTML = loading(`Searching for “${query}”…`);
  let d;
  try {
    d = await api.get(`/api/v1/stocks/search?q=${encodeURIComponent(query)}&limit=40`);
  } catch (err) {
    view.innerHTML = errorPanel(err);
    return;
  }
  const results = d.results || [];
  view.innerHTML = `
    <div class="view-head"><div><h1 class="view-title">Search</h1><div class="view-sub">${results.length} matches for “${esc(query)}”</div></div></div>
    <div class="panel">
      <div class="table-wrap"><table class="data">
        <thead><tr><th>Symbol</th><th>Name</th><th>Exchange</th><th>CIK</th><th>Source</th></tr></thead>
        <tbody>${results.map((r) => `<tr>
          <td><span class="ticker" data-sym="${esc(r.symbol)}">${esc(r.symbol)}</span></td>
          <td class="wrap">${esc(r.name)}</td><td>${esc(r.exchange || "—")}</td><td class="sub">${esc(r.cik || "—")}</td>
          <td class="sub">${esc(r.source)}</td>
        </tr>`).join("") || `<tr><td colspan="5" class="muted">No matches.</td></tr>`}</tbody>
      </table></div>
    </div>`;
  $$(".ticker").forEach((el) => { el.onclick = () => navigate(el.dataset.sym); });
}

function quoteHeader(quote) {
  if (!quote || !quote.price || quote.price.available === false) {
    const reason = quote?.status?.reason || quote?.price?.reason || "No price provider configured. Set FINNHUB_API_KEY, TWELVEDATA_API_KEY or ALPHAVANTAGE_API_KEY to enable quotes.";
    return `<div class="quote-na">${esc(reason)}</div>`;
  }
  const p = quote.price;
  const chg = quote.change?.value;
  const pct = quote.change_percent?.value;
  return `<div class="quote-price">$${num(p.value, 2)}</div>
    <div class="quote-change ${dirClass(pct)}">${chg === null || chg === undefined ? "—" : signed(chg)} ${pct === null || pct === undefined ? "" : `(${signed(pct * 100)}%)`}</div>
    <div class="quote-meta">${esc(quote.quote_time?.value || "")} · ${dcBadge(p.data_class)} ${esc(p.provenance?.source_name || "")}</div>`;
}

function profileKv(profile) {
  if (!profile) return `<div class="panel-body muted">No profile available.</div>`;
  const rows = [
    ["Name", profile.name],
    ["Ticker", { value: profile.symbol, available: true }],
    ["Exchange", profile.exchange],
    ["Sector", profile.sector],
    ["Industry", profile.industry],
    ["SIC code", profile.sic_code],
    ["Headquarters", profile.headquarters],
    ["Website", profile.website],
    ["Phone", profile.phone],
    ["Fiscal year end", profile.fiscal_year_end],
    ["State of incorporation", profile.state_of_incorporation],
    ["LEI", profile.lei],
    ["Category", profile.category],
    ["Former names", profile.former_names],
    ["Description", profile.description],
  ];
  return `<dl class="kv">${rows.map(([label, f]) => {
    let value;
    if (!f) value = '<span class="na">—</span>';
    else if (f.available === false || f.value === null || f.value === undefined) value = `<span class="na" title="${esc(f.reason || "")}">n/a</span>`;
    else if (label === "Website" && /^https?:\/\//.test(String(f.value))) value = `<a href="${esc(f.value)}" target="_blank" rel="noopener noreferrer">${esc(f.value)}</a>`;
    else value = `<span title="${provTitle(f)}">${esc(f.value)}</span>`;
    return `<dt>${esc(label)}</dt><dd class="${(!f || f.available === false) ? "na" : ""}">${value}</dd>`;
  }).join("")}</dl>`;
}

function statementTable(statement, periods) {
  if (!statement || !statement.lines || !statement.lines.length) {
    return `<div class="panel-body muted small">No reported lines for this statement.</div>`;
  }
  return `<div class="table-wrap"><table class="data">
    <thead><tr><th>Line item</th>${periods.map((p) => `<th class="num">${esc(p)}</th>`).join("")}</tr></thead>
    <tbody>${statement.lines.map((line) => {
      const byPeriod = new Map(line.values.map((v) => [v.period_end, v]));
      return `<tr><td>${esc(line.label)}</td>${periods.map((p) => {
        const v = byPeriod.get(p);
        if (!v) return `<td class="num"><span class="na">—</span></td>`;
        let text;
        if (v.unit === "USD") text = "$" + compact(v.value);
        else if (v.unit === "USD/shares") text = "$" + num(v.value, 2);
        else if (v.unit === "shares") text = compact(v.value);
        else text = num(v.value, 2);
        return `<td class="num" title="${esc(v.form || "")}">${esc(text)}</td>`;
      }).join("")}</tr>`;
    }).join("")}</tbody>
  </table></div>`;
}

async function renderStock(symbolRaw) {
  const symbol = String(symbolRaw || "").toUpperCase();
  const view = $("#view");
  view.innerHTML = loading(`Loading ${symbol}…`);
  let data;
  try {
    data = await api.get(`/api/v1/stocks/${encodeURIComponent(symbol)}/full?period=1y&interval=daily`);
  } catch (err) {
    if (err.status === 400 || err.status === 404) {
      toast(`${symbol}: not found — searching`, "error");
      return renderSearch(symbol);
    }
    view.innerHTML = errorPanel(err);
    return;
  }

  const profile = data.profile;
  const name = profile?.name?.available ? profile.name.value : symbol;
  const exchange = profile?.exchange?.available ? profile.exchange.value : "";
  const sector = profile?.sector?.available ? profile.sector.value : "";
  const cik = profile?.cik || "";
  const sections = data.sections || {};

  view.innerHTML = `
    <div class="stock-head">
      <div class="stock-id">
        <div class="stock-symbol">${esc(symbol)}</div>
        <div class="stock-name">${esc(name)}</div>
        <div class="stock-meta">
          ${exchange ? `<span>${esc(exchange)}</span>` : ""}
          ${cik ? `<span>CIK ${esc(cik)}</span>` : ""}
          ${sector ? `<span>${esc(sector)}</span>` : ""}
          ${dcBadge("regulatory")}
        </div>
      </div>
      <div class="stock-quote">${quoteHeader(data.quote)}</div>
    </div>
    <div class="tabs" id="stock-tabs">
      <button class="tab active" data-tab="overview">Overview</button>
      <button class="tab" data-tab="financials">Financials</button>
      <button class="tab" data-tab="filings">Filings</button>
      <button class="tab" data-tab="insiders">Insiders</button>
      <button class="tab" data-tab="news">News</button>
      <button class="tab" data-tab="chart">Chart</button>
    </div>
    <div id="stock-body"></div>`;

  const body = $("#stock-body");

  const show = (tab) => {
    $$("#stock-tabs .tab").forEach((el) => el.classList.toggle("active", el.dataset.tab === tab));
    if (tab === "overview") body.innerHTML = stockOverview(data);
    else if (tab === "financials") { body.innerHTML = stockFinancials(data); bindFinancials(data); }
    else if (tab === "filings") body.innerHTML = stockFilings(data);
    else if (tab === "insiders") body.innerHTML = stockInsiders(data);
    else if (tab === "news") body.innerHTML = stockNewsTab(data);
    else if (tab === "chart") { body.innerHTML = stockChartTab(data); bindStockChart(data); }
    flushCharts();
  };

  $$("#stock-tabs .tab").forEach((el) => { el.onclick = () => show(el.dataset.tab); });
  show("overview");
}

function stockOverview(data) {
  const q = data.quote || {};
  const ratios = (data.ratios?.ratios || []);
  const events = data.events || {};
  const profile = data.profile;
  const quoteMetrics = [
    ["Price", q.price, { formatter: (v) => "$" + num(v, 2) }],
    ["Change", q.change, { formatter: (v) => signed(v) }],
    ["Change %", q.change_percent, { formatter: (v) => signed(v * 100) + "%" }],
    ["Open", q.open, { formatter: (v) => "$" + num(v, 2) }],
    ["High", q.high, { formatter: (v) => "$" + num(v, 2) }],
    ["Low", q.low, { formatter: (v) => "$" + num(v, 2) }],
    ["Previous close", q.previous_close, { formatter: (v) => "$" + num(v, 2) }],
    ["Volume", q.volume, { formatter: (v) => compact(v) }],
    ["Market cap", q.market_cap, { formatter: (v) => "$" + compact(v) }],
    ["52-week high", q.fifty_two_week_high, { formatter: (v) => "$" + num(v, 2) }],
    ["52-week low", q.fifty_two_week_low, { formatter: (v) => "$" + num(v, 2) }],
    ["P/E", q.pe_ratio, { formatter: (v) => num(v, 2) }],
    ["EPS", q.eps, { formatter: (v) => "$" + num(v, 2) }],
    ["Beta", q.beta, { formatter: (v) => num(v, 2) }],
  ];
  return `
    <div class="grid cols-2">
      <div class="panel">
        <div class="panel-head"><span class="panel-title">Company profile</span>${dcBadge("regulatory")}</div>
        ${profileKv(profile)}
        <div class="panel-note">Source: SEC EDGAR submissions. Sector is derived from the SIC code range.</div>
      </div>
      <div>
        <div class="panel" style="margin-bottom:12px">
          <div class="panel-head"><span class="panel-title">Market information</span>${q.price ? dcBadge(q.price.data_class) : ""}</div>
          <div class="grid auto-220" style="padding:10px">${quoteMetrics.map(([label, f, o]) => metric(label, f, o)).join("")}</div>
          ${!q.price || q.price.available === false ? `<div class="panel-note">${esc(q.status?.reason || "No quote provider configured. Price, volume, market cap and valuation metrics are unavailable.")}</div>` : ""}
        </div>
        <div class="panel">
          <div class="panel-head"><span class="panel-title">Key ratios</span>${dcBadge("derived")}</div>
          <div class="grid auto-220" style="padding:10px">
            ${ratios.length ? ratios.map((r) => metric(r.label, r.value, { sub: r.formula || "" })).join("") : '<div class="muted small" style="padding:6px">No ratios available.</div>'}
          </div>
          <div class="panel-note">Derived from reported XBRL facts. Price-dependent ratios are explicitly unavailable without a quote feed.</div>
        </div>
      </div>
    </div>
    <div class="panel" style="margin-top:12px">
      <div class="panel-head"><span class="panel-title">Events</span>${dcBadge("regulatory")} ${dcBadge("estimated")}</div>
      <div class="table-wrap"><table class="data"><thead><tr><th>Event</th><th>Date</th><th>Detail</th></tr></thead><tbody>
        <tr><td>Last annual report</td><td>${esc(events.last_annual_report?.filing_date || "—")}</td><td class="sub">${esc(events.last_annual_report?.form || "")} ${events.last_annual_report?.url ? `<a href="${esc(events.last_annual_report.url)}" target="_blank" rel="noopener">open</a>` : ""}</td></tr>
        <tr><td>Last quarterly report</td><td>${esc(events.last_quarterly_report?.filing_date || "—")}</td><td class="sub">${esc(events.last_quarterly_report?.form || "")} ${events.last_quarterly_report?.url ? `<a href="${esc(events.last_quarterly_report.url)}" target="_blank" rel="noopener">open</a>` : ""}</td></tr>
        <tr><td>Next earnings estimate</td><td>${esc(events.next_earnings_estimate?.date || "—")}</td><td class="sub">${esc(events.next_earnings_estimate?.note || "Not available")} ${events.next_earnings_estimate ? '<span class="dc dc-estimated">estimated</span>' : ""}</td></tr>
      </tbody></table></div>
      <div class="panel-note">The next-earnings date is a heuristic (last quarterly filing + 91 days), not a company-confirmed date.</div>
    </div>`;
}

function stockFinancials(data) {
  const fin = data.financials;
  if (!fin || (!fin.annual?.length && !fin.quarterly?.length)) {
    return `<div class="panel"><div class="panel-body muted">${esc(fin?.status?.reason || "No XBRL financial statements available for this filer.")}</div></div>`;
  }
  return `
    <div class="panel">
      <div class="panel-head">
        <span class="panel-title">Financial statements</span>
        <div class="btn-row"><button class="btn small" id="fin-annual">Annual</button><button class="btn small" id="fin-quarterly">Quarterly</button></div>
      </div>
      <div id="fin-body"></div>
      <div class="panel-note">Source: SEC XBRL company facts. Values are as reported; derived lines are marked. Periods are fiscal period end dates. Currency USD.</div>
    </div>`;
}

function bindFinancials(data) {
  const fin = data.financials;
  const draw = (mode) => {
    const statements = mode === "annual" ? fin.annual : fin.quarterly;
    const periods = mode === "annual" ? fin.periods_annual : fin.periods_quarterly;
    $("#fin-annual").classList.toggle("primary", mode === "annual");
    $("#fin-quarterly").classList.toggle("primary", mode === "quarterly");
    $("#fin-body").innerHTML = statements.map((st) => `
      <div class="panel-head" style="background:#0b1118"><span class="panel-title">${esc(st.name)}</span><span class="muted small">${periods.length} periods</span></div>
      ${statementTable(st, periods)}
    `).join("");
  };
  $("#fin-annual").onclick = () => draw("annual");
  $("#fin-quarterly").onclick = () => draw("quarterly");
  draw("annual");
}

function stockFilings(data) {
  const filings = data.filings || [];
  const ownership = data.ownership || [];
  return `
    <div class="panel">
      <div class="panel-head"><span class="panel-title">SEC filings</span><span class="muted small">${filings.length} recent</span></div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>Form</th><th>Filed</th><th>Period</th><th>Description</th><th>Accession</th><th></th></tr></thead>
        <tbody>${filings.map((f) => `<tr>
          <td><b>${esc(f.form)}</b>${f.is_xbrl ? ' <span class="tag">XBRL</span>' : ""}</td>
          <td>${esc(f.filing_date)}</td><td>${esc(f.report_date || "—")}</td>
          <td class="wrap sub">${esc(f.description || f.items || "")}</td>
          <td class="sub">${esc(f.accession)}</td>
          <td><a href="${esc(f.url)}" target="_blank" rel="noopener noreferrer">open</a></td>
        </tr>`).join("") || `<tr><td colspan="6" class="muted">No filings returned.</td></tr>`}</tbody>
      </table></div>
      <div class="panel-note">Links point to the original SEC EDGAR archive.</div>
    </div>
    <div class="panel" style="margin-top:12px">
      <div class="panel-head"><span class="panel-title">Ownership-related filings</span><span class="muted small">13F / 13D / 13G</span></div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>Form</th><th>Filed</th><th>Period</th><th>Note</th><th></th></tr></thead>
        <tbody>${ownership.map((o) => `<tr>
          <td>${esc(o.form)}</td><td>${esc(o.filing_date)}</td><td>${esc(o.report_date || "—")}</td>
          <td class="wrap sub">${esc(o.note || "")}</td>
          <td><a href="${esc(o.url)}" target="_blank" rel="noopener noreferrer">open</a></td>
        </tr>`).join("") || `<tr><td colspan="5" class="muted">No ownership filings in the recent window.</td></tr>`}</tbody>
      </table></div>
      <div class="panel-note">Issuer submissions only. Parsed institutional holdings are a roadmap item.</div>
    </div>`;
}

function stockInsiders(data) {
  const insiders = data.insiders || [];
  const totalValue = insiders.reduce((acc, t) => acc + ((t.shares || 0) * (t.price || 0)), 0);
  return `
    <div class="panel">
      <div class="panel-head"><span class="panel-title">Insider transactions · Form 4</span><span class="muted small">${insiders.length} recent · gross $${compact(totalValue)}</span></div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>Filed</th><th>Transaction</th><th>Owner</th><th>Relationship</th><th>Security</th><th>Code</th><th class="num">Shares</th><th class="num">Price</th><th class="num">Value</th><th class="num">After</th><th></th></tr></thead>
        <tbody>${insiders.map((t) => `<tr>
          <td>${esc(t.filing_date)}</td><td>${esc(t.transaction_date || "—")}</td>
          <td>${esc(t.owner)}</td><td class="sub">${esc(t.relationship || "")}</td>
          <td class="sub">${esc(t.security || "")}</td><td>${esc(t.code || "")} ${esc(t.acquired_disposed || "")}</td>
          <td class="num">${t.shares === null ? "—" : num(t.shares, 0)}</td>
          <td class="num">${t.price === null ? "—" : "$" + num(t.price, 2)}</td>
          <td class="num">${t.shares === null || t.price === null ? "—" : "$" + compact(t.shares * t.price)}</td>
          <td class="num">${t.shares_after === null ? "—" : num(t.shares_after, 0)}</td>
          <td><a href="${esc(t.url)}" target="_blank" rel="noopener noreferrer">open</a></td>
        </tr>`).join("") || `<tr><td colspan="11" class="muted">No Form 4 transactions in the recent window.</td></tr>`}</tbody>
      </table></div>
      <div class="panel-note">Codes: S = sale, P = purchase, A = award, M = option exercise, F = tax withholding. Parsed from the original Form 4 XML.</div>
    </div>`;
}

function stockNewsTab(data) {
  const news = data.news || [];
  return `<div class="panel">
    <div class="panel-head"><span class="panel-title">Company news</span><span class="muted small">${news.length} items</span></div>
    ${newsList(news, { limit: 60 })}
    <div class="panel-note">${esc(data.sections?.news?.reason || "Headlines and short summaries only. Full articles remain with the publisher.")}</div>
  </div>`;
}

function stockChartTab(data) {
  const h = data.history;
  if (!h || !h.bars || !h.bars.length) {
    return `<div class="panel unavailable">
      <div class="panel-head"><span class="panel-title">Price history</span><span class="tag">unavailable</span></div>
      <div class="panel-body">
        <div class="unavailable-reason">${esc(h?.status?.reason || "No historical price provider is configured. Default keyless sources do not provide an equity OHLCV feed.")}
          <span class="req">Enable an optional free-tier provider by setting <code>FINNHUB_API_KEY</code>, <code>TWELVEDATA_API_KEY</code> or <code>ALPHAVANTAGE_API_KEY</code>, then restart the server.</span>
        </div>
      </div>
    </div>`;
  }
  const bars = h.bars;
  const closes = bars.map((b) => b.close);
  const last = closes[closes.length - 1];
  const high = Math.max(...bars.map((b) => b.high ?? b.close));
  const low = Math.min(...bars.map((b) => b.low ?? b.close));
  const first = closes[0];
  const ret = first ? last / first - 1 : null;
  return `
    <div class="grid auto-220" style="margin-bottom:12px">
      <div class="metric"><div class="metric-label">Last close</div><div class="metric-value">$${num(last, 2)}</div><div class="metric-sub">${esc(bars[bars.length - 1].date)}</div></div>
      <div class="metric"><div class="metric-label">Period return</div><div class="metric-value ${dirClass(ret)}">${ret === null ? "—" : signed(ret * 100) + "%"}</div><div class="metric-sub">${esc(h.period)}</div></div>
      <div class="metric"><div class="metric-label">Period high</div><div class="metric-value">$${num(high, 2)}</div></div>
      <div class="metric"><div class="metric-label">Period low</div><div class="metric-value">$${num(low, 2)}</div></div>
    </div>
    <div class="panel">
      <div class="panel-head"><span class="panel-title">Price chart · ${esc(h.interval)}</span>${dcBadge(h.status?.data_class || "eod")} <span class="muted small">${esc(h.status?.sources?.join(", ") || "")}</span></div>
      <div class="chart-controls">
        <label class="chk"><input type="checkbox" id="ov-sma20" checked> SMA20</label>
        <label class="chk"><input type="checkbox" id="ov-sma50" checked> SMA50</label>
        <label class="chk"><input type="checkbox" id="ov-sma200"> SMA200</label>
        <label class="chk"><input type="checkbox" id="ov-bb"> Bollinger</label>
        <label class="chk"><input type="checkbox" id="pane-vol" checked> Volume</label>
        <label class="chk"><input type="checkbox" id="pane-rsi"> RSI</label>
        <label class="chk"><input type="checkbox" id="pane-macd"> MACD</label>
      </div>
      <div id="stock-chart" style="padding:8px"></div>
      <div class="panel-note">Indicators are computed locally from the provider's OHLCV bars. Prices may be delayed or end-of-day depending on the provider.</div>
    </div>`;
}

function bindStockChart(data) {
  const h = data.history;
  const draw = () => {
    const overlays = [];
    if ($("#ov-sma20")?.checked) overlays.push("sma20");
    if ($("#ov-sma50")?.checked) overlays.push("sma50");
    if ($("#ov-sma200")?.checked) overlays.push("sma200");
    if ($("#ov-bb")?.checked) overlays.push("bb_upper", "bb_middle", "bb_lower");
    priceChart($("#stock-chart"), h.bars, h.indicators, {
      overlays,
      showVolume: !!$("#pane-vol")?.checked,
      showRsi: !!$("#pane-rsi")?.checked,
      showMacd: !!$("#pane-macd")?.checked,
    });
  };
  ["ov-sma20", "ov-sma50", "ov-sma200", "ov-bb", "pane-vol", "pane-rsi", "pane-macd"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.onchange = draw;
  });
  draw();
}

/* --------------------------------------------------------------------- start */
boot();
