# Phase 1 — Reference Project Research

Research performed before implementation. The goal was to learn architecture and
UI patterns, **not** to copy code. Licenses were checked for every repository.

## 1. Comparison

| Project | Stack | Data approach | License | What we took | What we avoided |
|---|---|---|---|---|---|
| **Fincept Terminal** | C++/Qt desktop shell + embedded Python analytics; plugin-style modules | Bundled/partner data services plus public feeds | AGPL-3.0 **plus** a separate commercial license, trademark and trade-dress restrictions | Modular screen/workspace concept; separation of analytics from UI | Any code, branding, screen layouts, command syntax, or visual identity. The license explicitly restricts derivative trade dress and commercial/internal use. |
| **OpenBB** | Python; provider extensions; FastAPI-based API; React/TypeScript UI in the platform edition | Large provider catalogue, many keyed | Apache-2.0 | Provider-adapter pattern; normalized models; extension registry; API-first design | Copying provider code. Many OpenBB providers depend on paid keys or providers we classify as restricted. |
| **OpenTerminal** | Next.js 15 / React 19 / TypeScript UI; Express API; SQLite | Aggregates *reverse-engineered* Nasdaq/TradingView/Yahoo endpoints with fallbacks | MIT | Widget/workspace UX, command palette, local-first portfolio, stale-while-revalidate cache idea | Its data strategy. The README itself says the endpoints are "reverse-engineered but widely used" and "not officially licensed." That conflicts with this project's source rules. |
| **alphai-tui** | Rust single binary; `ratatui` TUI | Yahoo Finance-style quotes plus AlphAI service | MIT | Keyboard-first, dense terminal UX; Rust is a viable future client | Yahoo data dependency (classified prohibited in our registry) and the proprietary AlphAI scoring service. |

## 2. Architecture lessons

1. **Provider adapters beat monoliths.** Every reference project that stayed
   maintainable isolated each upstream behind a small module with a uniform
   return shape. We adopt `Provider` classes with a shared `FetchResult`.
2. **Normalization is the product.** Raw provider payloads differ wildly. The
   value is in a stable internal schema with provenance. We make provenance a
   first-class field, not an afterthought.
3. **Partial success is mandatory.** A stock page touches filings, facts,
   news, and macro. One timeout must not blank the page. Every section returns
   its own status, source list, and error.
4. **Local-first beats account-first.** Portfolios, watchlists and alerts live
   in local SQLite; nothing is transmitted to a third party.
5. **A terminal is a command surface, not a dashboard.** Search-first,
   keyboard-driven navigation with a persistent command line is the defining
   interaction. We implement our own command vocabulary (`AAPL`, `MARKET`,
   `NEWS`, `ECON`, `PORT`, `SCREEN`, `COMPARE`, `SOURCES`, `HELP`) rather than
   copying any proprietary function-code syntax.

## 3. Stack decision

**Chosen:** Python 3.11+ backend, FastAPI, httpx (async), Pydantic v2, stdlib
`sqlite3`, and a dependency-free static frontend (vanilla ES modules + SVG
charts) served by the same FastAPI process.

**Why not the alternatives:**

- **Electron/React desktop:** heavier install, larger attack surface, and a
  Node toolchain requirement on Fedora/Ubuntu. A local web app gives the same
  terminal feel with one Python process and no build step.
- **Rust/TUI:** excellent for a TUI, but a graphical multi-panel research
  terminal with charts and tables is faster to deliver and easier to extend in
  the browser. The API remains usable by a future TUI client.
- **Next.js + Express:** duplicates runtimes and introduces a build pipeline.
  The reference project's UI is good, but its data layer is not acceptable here.
- **PostgreSQL/Redis:** unnecessary for a single-user local terminal. SQLite in
  WAL mode is sufficient; the storage layer is isolated so PostgreSQL can be
  added later.

**Frontend choice:** no CDN, no bundler, no framework. This keeps the install
zero-cost and offline-capable after the first load, and avoids supply-chain and
licensing surprises. Charts are drawn with SVG/DOM.

## 4. Source verification results

Full machine-readable registry: `meridian/data/sources.json`.
Human-readable notes: `docs/DATA_SOURCES.md`.

Key findings from live verification:

- **SEC EDGAR** — documented JSON endpoints work without a key. A descriptive
  User-Agent and the published fair-access rate limit are required.
- **Nasdaq Trader** — the documented `ftp://ftp.nasdaqtrader.com/...` host is
  blocked in some networks; the documented HTTPS mirror
  `https://www.nasdaqtrader.com/dynamic/SymDir/...` works. This is reference
  data only, not quotes.
- **FRED** — the public CSV graph endpoint works without a key and is suitable
  for EOD/historical macro series. FRED's JSON API requires a key; we do not
  require it.
- **World Bank / DBnomics / BLS / US Treasury / ECB / Frankfurter** — documented
  keyless endpoints verified.
- **Stooq** — now serves a JavaScript proof-of-work challenge instead of CSV.
  We do **not** solve or bypass that challenge. The provider ships disabled and
  documents the reason.
- **Yahoo Finance, TradingView, StockAnalysis, Google Finance, StockCharts** —
  classified prohibited/unverified in the prior registry. No collector exists.
- **Nasdaq.com, MarketWatch, Finviz** — no approved automated endpoint. No
  collector exists.
- **CoinGecko** — TLS handshake failed from this environment; left disabled
  until reachable and reviewed.

## 5. Deliberate limitations

The approved keyless sources do **not** provide a licensed real-time US equity
quote feed. The terminal therefore:

- labels FRED index observations as **EOD**;
- labels SEC data as **regulatory**;
- labels computed ratios as **derived**;
- returns **unavailable** (with a reason) for fields that need a quote feed;
- supports optional free-tier keyed price providers (Alpha Vantage, Finnhub,
  Twelve Data) that the user can enable with their own key.

No delayed or historical value is ever labelled real-time.
