# Meridian Terminal

**A self-hosted, open-source financial research terminal built on public data with provenance.**

Meridian is a local-first alternative to expensive research terminals. It runs as a
single Python process, serves its own keyboard-driven web UI, stores everything in
SQLite, and requires **no paid API keys** for its default feature set.

Every value is either:

- present, with its source, observation time, retrieval time, data class and
  transformations attached, or
- explicitly **unavailable**, with a reason and the capability required to enable it.

Meridian never fabricates a price, ratio, estimate or headline to fill a gap.

```
┌──────────────────────────────────────────────────────────────────┐
│  MERIDIAN  TERMINAL                        14:32:07  ● 10 sources│
│  › AAPL_                                                         │
│  MARKET  NEWS  ECON  SCREEN  COMPARE  PORT  WATCH  SOURCES  HELP  │
├──────────────────────────────────────────────────────────────────┤
│  AAPL  Apple Inc.                       $—  no quote feed        │
│  NASDAQ · CIK 0000320193 · Technology Hardware                    │
│  [Overview] [Financials] [Filings] [Insiders] [News] [Chart]      │
└──────────────────────────────────────────────────────────────────┘
```

---

## What it does

| Area | What is included | Default source |
|---|---|---|
| Company profile | Name, exchange, sector, industry, SIC, HQ, website, LEI, former names | SEC EDGAR submissions |
| Financial statements | Income statement, balance sheet, cash flow, annual and quarterly, standardized lines and derived gross profit / free cash flow | SEC XBRL company facts |
| Ratios | Margins, returns, leverage, liquidity, growth, EPS — with formulas | Derived from SEC XBRL |
| Filings | Recent 10-K/10-Q/8-K/Form 4 and ownership filings, links to the original archive | SEC EDGAR |
| Insiders | Parsed Form 4 transactions: owner, relationship, code, shares, price, value, shares after | SEC Form 4 XML |
| Symbol directory | Full Nasdaq Trader listing directory with filters and saved screens | Nasdaq Trader HTTPS mirror |
| Market overview | Index levels (EOD), policy/market rates, FX reference rates, Treasury curve, macro series | FRED, U.S. Treasury, Frankfurter/ECB |
| Economics | U.S. macro, labour, rates, yield curve, World Bank and IMF/ECB comparisons | FRED, BLS, World Bank, DBnomics, ECB |
| News | Curated public RSS headlines and short summaries, deduplicated and symbol-filtered | Publisher RSS feeds |
| Portfolio | Local portfolios, weighted-average-cost accounting, dividends, realised P&L, allocation, valuation when a quote feed exists | Local SQLite |
| Watchlists & alerts | Local lists and price/change/volume alerts evaluated on demand or in the background loop | Local SQLite |
| Source registry | Machine-readable permissions, status, rate limits, terms and live provider health | `meridian/data/sources.json` |

The UI includes:

- command bar and hash routing (`AAPL`, `MARKET`, `NEWS`, `ECON`, `SCREEN`,
  `COMPARE`, `PORT`, `WATCH`, `SOURCES`, `HELP`);
- provenance tooltips and data-class badges on every value;
- sortable/filterable tables and saved screens;
- dependency-free SVG line, sparkline and candlestick charts with SMA/EMA/RSI/
  MACD/Bollinger/volume panes;
- explicit "unavailable" panels instead of blank or invented data.

---

## Honest data limitations

These are deliberate design constraints, not bugs.

1. **No default real-time US equity quote feed.** The keyless public sources in
   this project do not provide one. Price, volume, market cap and price-dependent
   ratios are marked unavailable unless you configure an optional provider.
2. **Index levels from FRED are end-of-day observations**, not live quotes. FRED
   aggregates third-party series; the source and series id are preserved.
3. **Treasury, ECB/Frankfurter, BLS, World Bank and DBnomics data are EOD,
   historical or reference data**, not tradeable live prices.
4. **No economic calendar by default.** A reliable keyless calendar was not found
   among the approved sources.
5. **No gainers/losers, sector performance or breadth** without a broad quote feed.
6. **No parsed institutional 13F holdings.** Issuer ownership filings are listed,
   but holdings are a roadmap item.
7. **News is headlines and short summaries only.** Full article text is never
   reproduced; links point to the publisher.
8. **Optional free-tier price providers may be delayed.** The UI labels them as
   delayed or EOD, never as real-time unless the upstream actually says so.

### Sources that are intentionally not used

- Hidden, undocumented or reverse-engineered endpoints.
- Paywall, login or CAPTCHA bypasses.
- Rate-limit evasion, identity rotation or header spoofing.
- Sources classified `PROHIBITED` or `UNVERIFIED` in the registry.

Stooq is disabled because its CSV endpoint returns a JavaScript proof-of-work
challenge. Yahoo Finance, TradingView, StockAnalysis, Google Finance and similar
sites are classified prohibited or unverified and have no collector. Public
reachability is not a licence.

See [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md) and the machine-readable
[`meridian/data/sources.json`](meridian/data/sources.json).

---

## Quick start

### Requirements

- Linux (tested on Fedora 44; Ubuntu 22.04+ should work)
- Python **3.11+** (developed and tested on 3.14; 3.12/3.13 should work)
- No Node.js, no database server, no paid API key

### Install from source

```bash
git clone <your-fork-or-copy> meridian-terminal
cd meridian-terminal

./install.sh
# or manually:
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
```

Set a contact address for the SEC fair-access User-Agent. This is required by SEC
policy and strongly recommended:

```bash
export MERIDIAN_CONTACT="you@example.com"
```

Run:

```bash
meridian
# or: python -m meridian
# or: uvicorn meridian.main:app --host 127.0.0.1 --port 8420
```

Use `meridian --help` for `--host`, `--port` and `--log-level`.

Open **http://127.0.0.1:8420**.

The database and cache live at `~/.local/share/meridian/meridian.db` by default.
Override with `MERIDIAN_DATA_DIR`.

### First commands

```text
AAPL            company research
MARKET          indices, rates, FX, Treasury curve, macro, news
ECON            economic dashboard and FRED series explorer
SCREEN          Nasdaq Trader symbol directory
COMPARE         side-by-side fundamentals (up to 8 symbols)
PORT            local portfolios and transactions
WATCH           watchlists and local alerts
SOURCES         source registry, provider health, cache
HELP            commands and keys
```

Keyboard: `/` focuses the command bar, `Alt+1…9` jumps to commands, `Esc` closes
modals.

### Docker

```bash
docker compose up --build
# open http://127.0.0.1:8420
```

The Compose file stores data in a named volume and sets a placeholder SEC contact.
Change `MERIDIAN_CONTACT` in `docker-compose.yml` before regular use.

### systemd (optional)

```ini
[Unit]
Description=Meridian Terminal
After=network-online.target

[Service]
User=%i
WorkingDirectory=/opt/meridian-terminal
Environment=MERIDIAN_CONTACT=you@example.com
Environment=MERIDIAN_DATA_DIR=%h/.local/share/meridian
ExecStart=/opt/meridian-terminal/.venv/bin/meridian
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Save as `meridian@.service`, then `systemctl --user enable --now meridian@$USER`.

---

## Configuration

Copy `.env.example` to `.env` for reference, but Meridian **does not load `.env`
automatically**. Export variables in your shell, use systemd/Compose, or use a
process manager.

| Variable | Default | Purpose |
|---|---|---|
| `MERIDIAN_HOST` | `127.0.0.1` | Bind address. Keep localhost unless you add auth and TLS. |
| `MERIDIAN_PORT` | `8420` | HTTP port. |
| `MERIDIAN_DATA_DIR` | `~/.local/share/meridian` | SQLite database and cache location. |
| `MERIDIAN_CONTACT` | empty | Contact inserted into the SEC User-Agent. |
| `MERIDIAN_USER_AGENT` | `MeridianTerminal/0.1 (...)` | Override the full User-Agent. |
| `MERIDIAN_API_TOKEN` | unset | Require `x-api-token` or `Authorization: Bearer` on `/api/*`. Health stays open. |
| `MERIDIAN_CORS_ORIGIN` | `http://127.0.0.1:8420` | Allowed browser origin. |
| `MERIDIAN_STATIC_DIR` | auto | Override the static UI directory. |
| `MERIDIAN_TIMEOUT` | `30` | HTTP timeout in seconds. |
| `MERIDIAN_MAX_RETRIES` | `3` | Retries for 408/425/429/5xx and network errors. |
| `MERIDIAN_BACKGROUND` | `true` | Purge expired cache and evaluate alerts every 5 minutes. |
| `MERIDIAN_LOG_LEVEL` | `INFO` | Python log level. |
| `FINNHUB_API_KEY` | unset | Optional quote/history provider. |
| `TWELVEDATA_API_KEY` | unset | Optional quote/history provider. |
| `ALPHAVANTAGE_API_KEY` | unset | Optional quote/history provider. |
| `MERIDIAN_PRICE_PROVIDER` | auto | Force `finnhub`, `twelvedata` or `alphavantage` when several keys exist. |
| `BLS_API_KEY` | unset | Optional; raises the BLS public quota. |

When any optional price key is present, quotes, price history, charts, portfolio
valuation and alerts become available. Free tiers may be delayed; data-class
badges reflect that.

---

## API

Interactive OpenAPI docs: **http://127.0.0.1:8420/docs**

Selected endpoints:

```text
GET  /api/v1/health
GET  /api/v1/meta
GET  /api/v1/config

GET  /api/v1/stocks/search?q=AAPL
GET  /api/v1/stocks/AAPL/full?period=1y&interval=daily
GET  /api/v1/stocks/AAPL/financials
GET  /api/v1/stocks/AAPL/ratios
GET  /api/v1/stocks/AAPL/filings
GET  /api/v1/stocks/AAPL/insiders
GET  /api/v1/stocks/compare?symbols=AAPL,MSFT

GET  /api/v1/market/overview
GET  /api/v1/market/treasury
GET  /api/v1/economics/dashboard
GET  /api/v1/economics/series?provider=fred&id=GDP
GET  /api/v1/news?limit=40
GET  /api/v1/screener?exchange=NASDAQ&etf=false

GET  /api/v1/sources
GET  /api/v1/sources/status
POST /api/v1/cache/clear

GET/POST/DELETE /api/v1/portfolio...
GET/POST/DELETE /api/v1/watchlists...
GET/POST/DELETE /api/v1/alerts...
```

Example:

```bash
curl -s http://127.0.0.1:8420/api/v1/stocks/AAPL/full?period=1y | jq '.sections'
```

Every section includes a `status` object:

```json
{
  "ok": true,
  "partial": false,
  "data_class": "regulatory",
  "sources": ["sec_edgar"],
  "errors": [],
  "reason": null,
  "cached": false
}
```

Full endpoint documentation: [`docs/API.md`](docs/API.md).

---

## Development

```bash
. .venv/bin/activate
pip install -e ".[dev]"

make test          # or: pytest
make run           # or: meridian
```

The test suite uses in-process HTTP mocks and synthetic fixtures. It does not
contact upstream providers.

```text
tests/
  test_indicators.py    SMA/EMA/RSI/MACD/Bollinger/returns/drawdown
  test_normalize.py     symbols, numbers, dates, HTML, provenance helpers
  test_cache.py         SQLite cache TTL, purge, clear, stats
  test_rate_limit.py    token buckets
  test_http.py          caching, retries, 4xx policy, stale fallback
  test_sec_parsing.py   XBRL extraction and statement assembly
  test_portfolio.py     weighted-average cost, sells, dividends, valuation
  test_aggregator.py    partial success, news filtering, screener
  test_registry.py      prohibited/unverified source policy
  test_alerts.py        local alert evaluation
  test_api.py           endpoint integration, CRUD, token guard, errors
```

### Project layout

```text
meridian/
  main.py              FastAPI app factory, lifespan, middleware, static mount
  config.py            environment configuration
  __main__.py          console entry point
  api/                 routers, dependencies, request/response schemas
  core/                aggregator, HTTP client, cache, DB, portfolio, alerts,
                       indicators, normalization, models, errors
  providers/           one adapter per source + registry
  data/sources.json    machine-readable source registry
  data/news_feeds.json curated feed list
web/                   no-build static UI (HTML/CSS/ES modules/SVG charts)
docs/                  research, architecture, sources, API, schema, roadmap
tests/                 offline test suite
```

---

## Design principles

1. **Provenance is part of the value.** A number without a source and timestamp
   is not usable research data.
2. **Partial success beats a blank page.** One failing provider never aborts a
   stock page; each section reports its own status.
3. **Unavailable is a valid answer.** Missing fields are labelled `n/a` with a
   reason and the capability needed to enable them.
4. **Local-first.** Portfolios, watchlists, alerts, cache and settings stay in
   SQLite. No account, no telemetry, no cloud.
5. **No evasion.** Only documented endpoints, conservative rate limits, honest
   User-Agent, and no paywall or anti-bot bypasses.
6. **Small dependency surface.** Python + FastAPI + httpx + Pydantic, vanilla
   frontend, SQLite. No Node build step and no external CDN.

More detail: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md),
[`docs/RESEARCH.md`](docs/RESEARCH.md).

---

## Roadmap

Near-term items include parsed institutional holdings, an earnings calendar with
a permitted source, provider-level circuit breakers, and optional PostgreSQL
support. See [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Contributing

Contributions are welcome if they respect the source policy:

- add or change a provider only with a documented endpoint and a registry entry;
- include the licence/terms status and a data class;
- add tests with fixtures, not live network calls;
- never add a paywall bypass, CAPTCHA solver, hidden endpoint or identity rotation.

## License

Apache-2.0. See [`LICENSE`](LICENSE).

## Disclaimer

Meridian is a research tool, not investment advice. Data may be delayed,
incomplete or incorrect. Verify material facts against the original source
before making decisions. Upstream terms and licences remain in force; the source
registry is research, not legal advice.
