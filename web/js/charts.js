// Dependency-free SVG charts: line, sparkline, candlestick with overlays and panes.
let uid = 0;
const nextId = (p) => `${p}-${++uid}`;

const C = {
  line: "#4cc2ff",
  grid: "#16212d",
  axis: "#40566c",
  text: "#6f8399",
  up: "#2fbf71",
  down: "#ef5350",
  sma20: "#f5b53d",
  sma50: "#4cc2ff",
  sma200: "#b388ff",
  ema20: "#4dd0c4",
  bb: "#5c6b7a",
  volume: "#3b6d91",
};

function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

function fmt(n, d = 2) {
  if (n === null || n === undefined || !isFinite(n)) return "—";
  const abs = Math.abs(n);
  const digits = abs >= 1000 ? 0 : abs >= 10 ? Math.min(d, 2) : d;
  return Number(n).toLocaleString(undefined, { maximumFractionDigits: digits });
}

function compact(n) {
  if (n === null || n === undefined || !isFinite(n)) return "—";
  const a = Math.abs(n);
  if (a >= 1e12) return (n / 1e12).toFixed(2) + "T";
  if (a >= 1e9) return (n / 1e9).toFixed(2) + "B";
  if (a >= 1e6) return (n / 1e6).toFixed(2) + "M";
  if (a >= 1e3) return (n / 1e3).toFixed(1) + "K";
  return fmt(n, 2);
}

function niceTicks(min, max, count = 4) {
  if (min === max) { min -= 1; max += 1; }
  const span = max - min;
  const raw = span / count;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const norm = raw / mag;
  const step = (norm >= 7.5 ? 10 : norm >= 3.5 ? 5 : norm >= 1.5 ? 2 : 1) * mag;
  const start = Math.ceil(min / step) * step;
  const ticks = [];
  for (let v = start; v <= max + step * 0.001; v += step) ticks.push(v);
  return ticks;
}

function xLabels(data, plot, count = 6) {
  const n = data.length;
  const out = [];
  const step = Math.max(1, Math.floor((n - 1) / (count - 1)));
  for (let i = 0; i < n; i += step) out.push(i);
  if (out[out.length - 1] !== n - 1) out.push(n - 1);
  return out.map((i) => ({
    x: plot.x(i),
    label: String(data[i].date ?? data[i].label ?? i),
  }));
}

// ---------------------------------------------------------------- line chart
export function lineChart(el, points, opts = {}) {
  if (!el) return;
  const raw = Array.isArray(points) ? points : [];
  const data = raw
    .map((p) => (typeof p === "number" ? { value: p } : p))
    .filter((p) => p && p.value !== null && p.value !== undefined && isFinite(p.value));
  if (data.length < 2) {
    el.innerHTML = `<div class="chart-empty">${esc(opts.empty || "No chartable observations.")}</div>`;
    return;
  }
  const W = Math.max(220, el.clientWidth || 560);
  const H = opts.height || 140;
  const pad = { l: opts.padLeft ?? 46, r: 8, t: 8, b: opts.hideAxis ? 6 : 18 };
  const plotW = W - pad.l - pad.r;
  const plotH = H - pad.t - pad.b;
  const color = opts.color || C.line;
  const vals = data.map((d) => d.value);
  let min = Math.min(...vals);
  let max = Math.max(...vals);
  if (opts.zeroBase) min = Math.min(0, min);
  const span = max - min || Math.abs(max) || 1;
  min -= span * 0.06;
  max += span * 0.06;
  const x = (i) => pad.l + (data.length === 1 ? plotW / 2 : (i / (data.length - 1)) * plotW);
  const y = (v) => pad.t + ((max - v) / (max - min)) * plotH;

  const ticks = opts.hideAxis ? [] : niceTicks(min, max, 4);
  const gid = nextId("g");
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(opts.label || "line chart")}">`;
  svg += `<defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0%" stop-color="${color}" stop-opacity=".22"/>
    <stop offset="100%" stop-color="${color}" stop-opacity="0"/></linearGradient></defs>`;

  for (const t of ticks) {
    const yy = y(t);
    svg += `<line x1="${pad.l}" y1="${yy.toFixed(1)}" x2="${W - pad.r}" y2="${yy.toFixed(1)}" stroke="${C.grid}" stroke-width="1"/>`;
    svg += `<text x="${pad.l - 6}" y="${(yy + 3).toFixed(1)}" fill="${C.text}" font-size="9" text-anchor="end">${esc(opts.tickFormat ? opts.tickFormat(t) : compact(t))}</text>`;
  }

  const path = data.map((d, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(d.value).toFixed(1)}`).join(" ");
  const area = `${path} L${x(data.length - 1).toFixed(1)},${(pad.t + plotH).toFixed(1)} L${x(0).toFixed(1)},${(pad.t + plotH).toFixed(1)} Z`;
  if (opts.fill !== false) svg += `<path d="${area}" fill="url(#${gid})"/>`;
  svg += `<path d="${path}" fill="none" stroke="${color}" stroke-width="1.4" stroke-linejoin="round" stroke-linecap="round"/>`;

  if (opts.baseline && min < 0 && max > 0) {
    const by = y(0);
    svg += `<line x1="${pad.l}" y1="${by.toFixed(1)}" x2="${W - pad.r}" y2="${by.toFixed(1)}" stroke="${C.axis}" stroke-dasharray="3 3" stroke-width="1"/>`;
  }

  if (!opts.hideAxis) {
    for (const l of xLabels(data, { x }, 5)) {
      svg += `<text x="${l.x.toFixed(1)}" y="${H - 5}" fill="${C.text}" font-size="9" text-anchor="middle">${esc(l.label)}</text>`;
    }
  }
  svg += `<rect id="${nextId("hit")}" x="${pad.l}" y="${pad.t}" width="${plotW}" height="${plotH}" fill="transparent"/>`;
  svg += `</svg>`;

  el.innerHTML = `<div class="chart-wrap">${svg}<div class="chart-tip hidden"></div></div>`;
  if (opts.tooltip === false) return;

  const wrap = el.querySelector(".chart-wrap");
  const tip = el.querySelector(".chart-tip");
  const svgEl = el.querySelector("svg");
  const hit = svgEl.lastElementChild;

  const move = (ev) => {
    const rect = svgEl.getBoundingClientRect();
    const scale = W / rect.width;
    const mx = (ev.clientX - rect.left) * scale;
    const ratio = (mx - pad.l) / plotW;
    const idx = Math.max(0, Math.min(data.length - 1, Math.round(ratio * (data.length - 1))));
    const d = data[idx];
    tip.innerHTML = `<div class="t-date">${esc(d.date ?? d.label ?? "")}</div>
      <div class="t-row"><span>${esc(opts.valueLabel || "Value")}</span><b>${esc(opts.tipFormat ? opts.tipFormat(d.value) : fmt(d.value, 2))}</b></div>`;
    tip.classList.remove("hidden");
    const px = (x(idx) / W) * rect.width;
    tip.style.left = `${Math.min(rect.width - tip.offsetWidth - 6, Math.max(6, px + 10))}px`;
    tip.style.top = "8px";
  };
  hit.addEventListener("mousemove", move);
  hit.addEventListener("mouseleave", () => tip.classList.add("hidden"));
  wrap.addEventListener("mouseleave", () => tip.classList.add("hidden"));
}

export function sparklineSVG(values, opts = {}) {
  const vals = (values || []).filter((v) => v !== null && v !== undefined && isFinite(v));
  const W = opts.width || 120;
  const H = opts.height || 34;
  if (vals.length < 2) return `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}"></svg>`;
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const span = max - min || 1;
  const color = opts.color || (vals[vals.length - 1] >= vals[0] ? C.up : C.down);
  const x = (i) => (i / (vals.length - 1)) * (W - 2) + 1;
  const y = (v) => H - 3 - ((v - min) / span) * (H - 6);
  const path = vals.map((v, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  return `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" preserveAspectRatio="none">
    <path d="${path}" fill="none" stroke="${color}" stroke-width="1.3" stroke-linejoin="round"/></svg>`;
}

// ---------------------------------------------------------- candlestick chart
export function priceChart(el, bars, indicators = {}, opts = {}) {
  if (!el) return;
  const data = (bars || []).filter((b) => b && b.close !== null && b.close !== undefined && isFinite(b.close));
  if (data.length < 2) {
    el.innerHTML = `<div class="chart-empty">${esc(opts.empty || "No historical bars available.")}</div>`;
    return;
  }
  const W = Math.max(320, el.clientWidth || 900);
  const pad = { l: 56, r: 12, t: 10, b: 20 };
  const plotW = W - pad.l - pad.r;
  const showVolume = opts.showVolume !== false;
  const showRsi = !!opts.showRsi;
  const showMacd = !!opts.showMacd;
  const overlays = opts.overlays || [];
  const gap = 16;
  const mainH = opts.mainHeight || 290;
  const volH = showVolume ? 52 : 0;
  const rsiH = showRsi ? 62 : 0;
  const macdH = showMacd ? 68 : 0;
  const H = pad.t + mainH + (volH ? gap + volH : 0) + (rsiH ? gap + rsiH : 0) + (macdH ? gap + macdH : 0) + pad.b;

  const overlayMap = {
    sma20: { key: "sma20", color: C.sma20, label: "SMA20" },
    sma50: { key: "sma50", color: C.sma50, label: "SMA50" },
    sma200: { key: "sma200", color: C.sma200, label: "SMA200" },
    ema20: { key: "ema20", color: C.ema20, label: "EMA20" },
    bb_upper: { key: "bb_upper", color: C.bb, label: "BB upper" },
    bb_middle: { key: "bb_middle", color: C.bb, label: "BB mid" },
    bb_lower: { key: "bb_lower", color: C.bb, label: "BB lower" },
  };

  const n = data.length;
  const x = (i) => pad.l + ((i + 0.5) / n) * plotW;
  const step = plotW / n;

  let lo = Math.min(...data.map((b) => b.low ?? b.close));
  let hi = Math.max(...data.map((b) => b.high ?? b.close));
  for (const o of overlays) {
    const arr = (indicators[o] && indicators[o].values) || [];
    for (const v of arr) {
      if (v === null || v === undefined || !isFinite(v)) continue;
      lo = Math.min(lo, v);
      hi = Math.max(hi, v);
    }
  }
  const span = hi - lo || 1;
  lo -= span * 0.05;
  hi += span * 0.05;
  const yMain = (v) => pad.t + ((hi - v) / (hi - lo)) * mainH;

  let svg = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="price chart">`;

  // main grid
  for (const t of niceTicks(lo, hi, 5)) {
    const yy = yMain(t);
    svg += `<line x1="${pad.l}" y1="${yy.toFixed(1)}" x2="${W - pad.r}" y2="${yy.toFixed(1)}" stroke="${C.grid}"/>`;
    svg += `<text x="${pad.l - 6}" y="${(yy + 3).toFixed(1)}" fill="${C.text}" font-size="9" text-anchor="end">${esc(fmt(t, 2))}</text>`;
  }

  // candles
  const bodyW = Math.max(1, Math.min(9, step * 0.62));
  for (let i = 0; i < n; i++) {
    const b = data[i];
    const open = b.open ?? b.close;
    const close = b.close;
    const high = b.high ?? Math.max(open, close);
    const low = b.low ?? Math.min(open, close);
    const up = close >= open;
    const color = up ? C.up : C.down;
    const cx = x(i);
    svg += `<line x1="${cx.toFixed(1)}" y1="${yMain(high).toFixed(1)}" x2="${cx.toFixed(1)}" y2="${yMain(low).toFixed(1)}" stroke="${color}" stroke-width="1"/>`;
    const top = yMain(Math.max(open, close));
    const bottom = yMain(Math.min(open, close));
    const h = Math.max(1, bottom - top);
    svg += `<rect x="${(cx - bodyW / 2).toFixed(1)}" y="${top.toFixed(1)}" width="${bodyW.toFixed(1)}" height="${h.toFixed(1)}" fill="${up ? color : color}" opacity="${up ? 0.85 : 0.85}" stroke="${color}" stroke-width=".5"/>`;
  }

  // overlays
  for (const o of overlays) {
    const meta = overlayMap[o];
    const arr = (indicators[o] && indicators[o].values) || [];
    if (!meta || arr.length < n) continue;
    let path = "";
    let started = false;
    for (let i = 0; i < n; i++) {
      const v = arr[i];
      if (v === null || v === undefined || !isFinite(v)) { started = false; continue; }
      path += `${started ? "L" : "M"}${x(i).toFixed(1)},${yMain(v).toFixed(1)} `;
      started = true;
    }
    if (path) svg += `<path d="${path}" fill="none" stroke="${meta.color}" stroke-width="1.1" opacity=".9" ${o.startsWith("bb") ? 'stroke-dasharray="3 3"' : ""}/>`;
  }

  // volume pane
  let paneTop = pad.t + mainH;
  if (showVolume) {
    paneTop += gap;
    const maxVol = Math.max(...data.map((b) => b.volume || 0), 1);
    const vy = (v) => paneTop + volH - (v / maxVol) * (volH - 2);
    svg += `<line x1="${pad.l}" y1="${(paneTop + volH).toFixed(1)}" x2="${W - pad.r}" y2="${(paneTop + volH).toFixed(1)}" stroke="${C.grid}"/>`;
    svg += `<text x="${pad.l - 6}" y="${(paneTop + 9).toFixed(1)}" fill="${C.text}" font-size="8.5" text-anchor="end">VOL</text>`;
    for (let i = 0; i < n; i++) {
      const b = data[i];
      const v = b.volume || 0;
      const up = (b.close ?? 0) >= (b.open ?? 0);
      const h = Math.max(0, paneTop + volH - vy(v));
      svg += `<rect x="${(x(i) - bodyW / 2).toFixed(1)}" y="${vy(v).toFixed(1)}" width="${bodyW.toFixed(1)}" height="${h.toFixed(1)}" fill="${up ? C.up : C.down}" opacity=".45"/>`;
    }
  }

  // rsi pane
  if (showRsi) {
    paneTop += (showVolume ? volH : 0) + gap;
    const arr = (indicators.rsi14 && indicators.rsi14.values) || [];
    const ry = (v) => paneTop + rsiH - (v / 100) * rsiH;
    svg += `<text x="${pad.l - 6}" y="${(paneTop + 9).toFixed(1)}" fill="${C.text}" font-size="8.5" text-anchor="end">RSI</text>`;
    for (const lvl of [30, 50, 70]) {
      svg += `<line x1="${pad.l}" y1="${ry(lvl).toFixed(1)}" x2="${W - pad.r}" y2="${ry(lvl).toFixed(1)}" stroke="${lvl === 50 ? C.grid : "#23384a"}" stroke-dasharray="${lvl === 50 ? "0" : "3 3"}"/>`;
      svg += `<text x="${W - pad.r + 2}" y="${(ry(lvl) + 3).toFixed(1)}" fill="${C.text}" font-size="8">${lvl}</text>`;
    }
    let path = "";
    let started = false;
    for (let i = 0; i < n; i++) {
      const v = arr[i];
      if (v === null || v === undefined || !isFinite(v)) { started = false; continue; }
      path += `${started ? "L" : "M"}${x(i).toFixed(1)},${ry(v).toFixed(1)} `;
      started = true;
    }
    if (path) svg += `<path d="${path}" fill="none" stroke="${C.sma20}" stroke-width="1.2"/>`;
  }

  // macd pane
  if (showMacd) {
    paneTop += (showVolume ? volH : 0) + (showRsi ? rsiH : 0) + gap;
    const macdArr = (indicators.macd && indicators.macd.values) || [];
    const sigArr = (indicators.macd_signal && indicators.macd_signal.values) || [];
    const histArr = (indicators.macd_histogram && indicators.macd_histogram.values) || [];
    const all = [...macdArr, ...sigArr, ...histArr].filter((v) => v !== null && v !== undefined && isFinite(v));
    const maxAbs = Math.max(...all.map((v) => Math.abs(v)), 0.0001);
    const my = (v) => paneTop + macdH / 2 - (v / maxAbs) * (macdH / 2 - 3);
    svg += `<text x="${pad.l - 6}" y="${(paneTop + 9).toFixed(1)}" fill="${C.text}" font-size="8.5" text-anchor="end">MACD</text>`;
    svg += `<line x1="${pad.l}" y1="${my(0).toFixed(1)}" x2="${W - pad.r}" y2="${my(0).toFixed(1)}" stroke="${C.grid}"/>`;
    for (let i = 0; i < n; i++) {
      const v = histArr[i];
      if (v === null || v === undefined || !isFinite(v)) continue;
      const y0 = my(0);
      const y1 = my(v);
      svg += `<rect x="${(x(i) - bodyW / 2).toFixed(1)}" y="${Math.min(y0, y1).toFixed(1)}" width="${bodyW.toFixed(1)}" height="${Math.abs(y1 - y0).toFixed(1)}" fill="${v >= 0 ? C.up : C.down}" opacity=".5"/>`;
    }
    for (const [arr, color] of [[macdArr, C.sma20], [sigArr, C.line]]) {
      let path = "";
      let started = false;
      for (let i = 0; i < n; i++) {
        const v = arr[i];
        if (v === null || v === undefined || !isFinite(v)) { started = false; continue; }
        path += `${started ? "L" : "M"}${x(i).toFixed(1)},${my(v).toFixed(1)} `;
        started = true;
      }
      if (path) svg += `<path d="${path}" fill="none" stroke="${color}" stroke-width="1.1"/>`;
    }
  }

  // x labels
  for (const l of xLabels(data, { x }, 6)) {
    svg += `<text x="${l.x.toFixed(1)}" y="${H - 5}" fill="${C.text}" font-size="9" text-anchor="middle">${esc(l.label)}</text>`;
  }

  svg += `<line class="crosshair" x1="0" y1="${pad.t}" x2="0" y2="${(H - pad.b).toFixed(1)}" stroke="#6f8399" stroke-width="1" stroke-dasharray="2 3" opacity="0"/>`;
  svg += `<rect class="hit" x="${pad.l}" y="${pad.t}" width="${plotW}" height="${H - pad.t - pad.b}" fill="transparent"/>`;
  svg += `</svg>`;

  el.innerHTML = `<div class="chart-wrap">${svg}<div class="chart-tip hidden"></div></div>`;
  if (opts.tooltip === false) return;

  const wrap = el.querySelector(".chart-wrap");
  const tip = el.querySelector(".chart-tip");
  const svgEl = el.querySelector("svg");
  const cross = svgEl.querySelector(".crosshair");
  const hit = svgEl.querySelector(".hit");

  const move = (ev) => {
    const rect = svgEl.getBoundingClientRect();
    const scale = W / rect.width;
    const mx = (ev.clientX - rect.left) * scale;
    const idx = Math.max(0, Math.min(n - 1, Math.floor(((mx - pad.l) / plotW) * n)));
    const b = data[idx];
    cross.setAttribute("x1", x(idx).toFixed(1));
    cross.setAttribute("x2", x(idx).toFixed(1));
    cross.setAttribute("opacity", "0.7");
    const chg = b.open ? ((b.close / b.open - 1) * 100) : null;
    tip.innerHTML = `<div class="t-date">${esc(b.date)}</div>
      <div class="t-row"><span>O</span><b>${esc(fmt(b.open))}</b></div>
      <div class="t-row"><span>H</span><b>${esc(fmt(b.high))}</b></div>
      <div class="t-row"><span>L</span><b>${esc(fmt(b.low))}</b></div>
      <div class="t-row"><span>C</span><b>${esc(fmt(b.close))}</b></div>
      ${chg !== null ? `<div class="t-row"><span>Chg</span><b class="${chg >= 0 ? "up" : "down"}">${chg.toFixed(2)}%</b></div>` : ""}
      ${b.volume ? `<div class="t-row"><span>Vol</span><b>${esc(compact(b.volume))}</b></div>` : ""}`;
    tip.classList.remove("hidden");
    const px = (x(idx) / W) * rect.width;
    tip.style.left = `${Math.min(rect.width - tip.offsetWidth - 6, Math.max(6, px + 12))}px`;
    tip.style.top = "10px";
  };
  hit.addEventListener("mousemove", move);
  hit.addEventListener("mouseleave", () => { tip.classList.add("hidden"); cross.setAttribute("opacity", "0"); });
  wrap.addEventListener("mouseleave", () => { tip.classList.add("hidden"); cross.setAttribute("opacity", "0"); });
}

export { compact, fmt };
