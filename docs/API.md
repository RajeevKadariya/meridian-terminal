# API Reference

Base URL: `http://127.0.0.1:8420`

Interactive OpenAPI: `/docs` · ReDoc: `/redoc` · OpenAPI JSON: `/openapi.json`

All endpoints return JSON. There is no mandatory authentication by default. If
`MERIDIAN_API_TOKEN` is set, every `/api/*` endpoint except `/api/v1/health`
requires one of:

```http
x-api-token: <token>
Authorization: Bearer <token>
```

---

## 1. Conventions

### Data classes

Every field carries a `data_class`:

| Class | Meaning |
|---|---|
| `realtime` | Live or near-live. Not available from the default sources. |
| `delayed` | Delayed quote/feed. Usually an optional price provider. |
| `eod` | End-of-day observation (FRED indices, Treasury, ECB/Frankfurter). |
| `historical` | Historical time series (macro, labour, news metadata). |
| `regulatory` | Reported filing/fact (SEC EDGAR, Form 4). |
| `derived` | Computed by Meridian from reported facts (ratios, SMA, etc.). |
| `estimated` | Heuristic, explicitly labelled (e.g. next earnings date). |
| `reference` | Directory/reference data (Nasdaq Trader symbol directory). |
| `unavailable` | No value; `reason` explains why. |

### Field envelope

Scalar values use a `Field` object:

```json
{
  "value": 189.95,
  "unit": "USD/shares",
  "currency": "USD",
  "available": true,
  "reason": null,
  "data_class": "delayed",
  "provenance": {
    "source_id": "finnhub",
    "source_name": "Finnhub",
    "source_url": "https://finnhub.io/...",
    "retrieved_at": "2026-11-07T14:32:07Z",
    "observed_at": "2026-11-07T14:30:00Z",
    "data_class": "delayed",
    "freshness": "fresh",
    "delay_seconds": 900,
    "transformations": ["json_normalize"],
    "notes": null,
    "upstream": null
  }
}
```

Missing values are never invented:

```json
{
  "value": null,
  "available": false,
  "reason": "No price provider configured.",
  "data_class": "unavailable",
  "provenance": { "source_id": "meridian", "source_name": "Meridian", "...": "..." }
}
```

### Section status

Every composite response includes a status per section:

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

A failed section has `ok: false`, `errors: [{provider, message, retryable}]` and a
human-readable `reason`. The rest of the response remains usable.

### Errors

| Status | Body | Meaning |
|---|---|---|
| 400 | `{"error":"invalid_symbol"}` or `{"error":"bad_request"}` | Invalid ticker, unknown field group, bad query. |
| 401 | `{"error":"unauthorized"}` | API token missing/invalid. |
| 404 | `{"error":"not_found"}` | Unknown resource, portfolio, filing or series. |
| 422 | FastAPI validation detail | Malformed request body/query. |
| 502 | `{"error":"provider_error","provider":"..."}` | Upstream failed after retries. |
| 503 | `{"error":"provider_disabled","provider":"..."}` | Required provider is disabled. |

Provider failures are normally absorbed into section status objects; 502 is
reserved for endpoints that cannot return a partial result.

### Refresh

`GET /api/v1/stocks/{symbol}/full?refresh=true` bypasses the HTTP cache for that
request. Other endpoints may add `?refresh=true` in a future release.

---

## 2. System

### `GET /api/v1/health`

Liveness and basic capability summary.

```json
{
  "status": "ok",
  "app": "Meridian Terminal",
  "version": "0.1.0",
  "time": "2026-11-07T14:32:07Z",
  "providers_enabled": 10,
  "price_provider": null,
  "database": "/home/user/.local/share/meridian/meridian.db",
  "bind": "127.0.0.1:8420"
}
```

### `GET /api/v1/meta`

Data classes, capability flags and command vocabulary.

### `GET /api/v1/config`

Non-secret runtime configuration: bind, TTLs, whether optional keys are
configured, and the selected price provider.

---

## 3. Stocks

### `GET /api/v1/stocks/search`

| Query | Type | Default | Notes |
|---|---|---|---|
| `q` | string | required | Ticker or company name, 1–80 chars. |
| `limit` | int | 20 | 1–100. |

Merges SEC and Nasdaq Trader results, de-duplicates by symbol and sorts by score.

### `GET /api/v1/stocks/{symbol}/full`

The main research payload. Groups are fetched concurrently.

| Query | Type | Default | Notes |
|---|---|---|---|
| `groups` | CSV | all | `profile,quote,history,financials,ratios,filings,insiders,ownership,news` |
| `period` | enum | `1y` | `1d,5d,1m,3m,6m,1y,2y,5y,max` |
| `interval` | enum | `daily` | `daily,weekly,monthly` |
| `refresh` | bool | false | Bypass cache. |

Response sections:

```json
{
  "symbol": "AAPL",
  "generated_at": "...",
  "profile": { "...": "CompanyProfile" },
  "quote": null,
  "history": null,
  "financials": { "...": "Financials" },
  "ratios": { "...": "Ratios" },
  "filings": [],
  "insiders": [],
  "ownership": [],
  "news": [],
  "events": {
    "last_annual_report": {"form": "10-K", "filing_date": "...", "url": "..."},
    "last_quarterly_report": {"form": "10-Q", "filing_date": "...", "url": "..."},
    "recent_current_reports": [],
    "next_earnings_estimate": {
      "date": "2026-02-01",
      "basis": "last 10-Q/6-K filing date + 91 days",
      "data_class": "estimated",
      "note": "Heuristic only. Not a company-confirmed earnings date."
    }
  },
  "sections": {
    "profile": {"ok": true, "data_class": "regulatory", "sources": ["sec_edgar"]},
    "quote": {"ok": false, "reason": "No enabled provider is available for this section."}
  }
}
```

### Other stock endpoints

| Endpoint | Returns |
|---|---|
| `GET /stocks/{symbol}` | Profile plus status. |
| `GET /stocks/{symbol}/quote` | Quote or explicit unavailable status. |
| `GET /stocks/{symbol}/history?period=1y&interval=daily` | OHLCV bars plus indicators. |
| `GET /stocks/{symbol}/financials` | Standardized annual/quarterly statements. |
| `GET /stocks/{symbol}/ratios` | Ratios with formulas. |
| `GET /stocks/{symbol}/filings?limit=40` | Recent SEC filings with archive links. |
| `GET /stocks/{symbol}/insiders?limit=25` | Parsed Form 4 transactions. |
| `GET /stocks/{symbol}/ownership?limit=25` | 13F/13D/13G filing list (not parsed holdings). |
| `GET /stocks/{symbol}/news?limit=40` | Symbol-filtered headlines. |
| `GET /stocks/{symbol}/events` | Filing-derived events and estimated next earnings. |
| `GET /stocks/compare?symbols=AAPL,MSFT&period=1y` | Up to 8 `StockFull` objects; per-symbol failures are returned as error sections. |

Invalid tickers return `400 invalid_symbol`. A syntactically valid ticker that
is absent from every directory and has no price provider also returns
`400 invalid_symbol`.

---

## 4. Market

| Endpoint | Returns |
|---|---|
| `GET /api/v1/market/overview` | Indices, rates, FX, Treasury curve, macro, news, explicit unavailable panels and section statuses. |
| `GET /api/v1/market/indices` | FRED EOD index series with history. |
| `GET /api/v1/market/movers` | Explicit unavailable object; broad quote scanning is not implemented. |
| `GET /api/v1/market/sectors` | Explicit unavailable object. |
| `GET /api/v1/market/breadth` | Explicit unavailable object. |
| `GET /api/v1/market/calendar` | Explicit unavailable object. |
| `GET /api/v1/market/treasury` | Official daily par yield curve and maturity changes. |
| `GET /api/v1/market/fx` | ECB/Frankfurter latest reference rates and 90-day history. |

Example Treasury response:

```json
{
  "as_of": "2026-11-06",
  "points": [{"maturity": "1 Mo", "yield": 4.12}, {"maturity": "10 Yr", "yield": 4.31}],
  "previous": {"date": "2026-11-05", "1 Mo": 4.03, "10 Yr": 4.29},
  "change_bps": {"1 Mo": 1.0, "10 Yr": 2.0},
  "history": [{"date": "2026-11-06", "1 Mo": 4.12, "10 Yr": 4.31}],
  "source": "us_treasury",
  "source_name": "U.S. Department of the Treasury",
  "source_url": "https://home.treasury.gov/...",
  "data_class": "eod",
  "status": {"ok": true, "data_class": "eod", "sources": ["us_treasury"]}
}
```

`/market/overview` performs independent provider calls concurrently. Cold
requests may take 10–20 seconds because FRED series are rate-limited; subsequent
requests are served from the SQLite cache.

---

## 5. Economics

| Endpoint | Returns |
|---|---|
| `GET /api/v1/economics/dashboard` | Macro, rates, labour, global/international comparisons, yield curve, catalogs and statuses. |
| `GET /api/v1/economics/indicators` | Curated FRED/BLS/World Bank/DBnomics catalogs. |
| `GET /api/v1/economics/series?provider=fred&id=GDP&limit=180` | One series. `provider` is `fred`, `bls`, `dbnomics`, `world_bank` or `ecb`. |
| `GET /api/v1/economics/series/{series_id}` | Shorthand for curated FRED/BLS series. |
| `GET /api/v1/economics/yield-curve` | Treasury curve. |
| `GET /api/v1/economics/global` | World Bank, DBnomics and ECB comparisons. |
| `GET /api/v1/economics/labour` | BLS labour dashboard. |

DBnomics ids use `provider/dataset/series`:

```bash
curl -s 'http://127.0.0.1:8420/api/v1/economics/series?provider=dbnomics&id=IMF/WEO/NGDP_RPCH'
```

---

## 6. News

### `GET /api/v1/news`

| Query | Type | Default | Notes |
|---|---|---|---|
| `limit` | int | 60 | 1–300. |
| `category` | string | null | Feed category, e.g. `markets`, `regulatory`, `central_banks`. |
| `q` | string | null | Case-insensitive title/summary search. |
| `symbol` | string | null | Filter using the symbol-specific aggregator path. |

```json
{
  "news": [
    {
      "id": "a1b2c3d4",
      "title": "Headline",
      "url": "https://publisher.example/article",
      "source": "Example Publisher",
      "published_at": "2026-11-07T12:00:00Z",
      "summary": "Short publisher-provided summary.",
      "category": "markets",
      "symbols": []
    }
  ],
  "status": {"ok": true, "sources": ["rss_news"]},
  "note": "Headlines and short summaries only. Full articles remain with the publisher."
}
```

### `GET /api/v1/news/feeds`

Lists enabled feeds. Disabled feeds are omitted from `list_feeds()`.

---

## 7. Screener

### `GET /api/v1/screener`

Reference-data screen over the Nasdaq Trader symbol directory.

| Query | Type | Default | Notes |
|---|---|---|---|
| `q` | string | null | Symbol/name substring. |
| `exchange` | string | null | e.g. `NASDAQ`, `NYSE`, `NYSE Arca`. |
| `etf` | bool | null | `true` = ETFs only, `false` = stocks only. |
| `include_test` | bool | false | Include test issues. |
| `sort` | enum | `symbol` | `symbol,name,exchange,etf`. |
| `direction` | enum | `asc` | `asc,desc`. |
| `limit` | int | 50 | 1–500. |
| `offset` | int | 0 | Pagination. |
| `enrich` | bool | false | Add quotes when a price provider exists. |
| `enrich_limit` | int | 25 | 1–50. |

`unavailable_filters` lists filters that require a quote feed. No price,
valuation or performance filter is silently ignored: the response says so.

### Saved screens

| Method | Endpoint | Body |
|---|---|---|
| GET | `/api/v1/screener/saved` | — |
| POST | `/api/v1/screener/saved` | `{"name":"My screen","criteria":{...}}` |
| DELETE | `/api/v1/screener/saved/{id}` | — |

---

## 8. Portfolio

Local only. No external transmission.

| Method | Endpoint | Body / notes |
|---|---|---|
| GET | `/api/v1/portfolio` | All portfolios with positions and valuation. |
| POST | `/api/v1/portfolio` | `{"name":"Core","currency":"USD"}` |
| GET | `/api/v1/portfolio/{pid}` | Positions, summary, allocation, status. |
| DELETE | `/api/v1/portfolio/{pid}` | Cascades transactions. |
| GET | `/api/v1/portfolio/{pid}/transactions` | Ledger. |
| POST | `/api/v1/portfolio/{pid}/transactions` | See below. |
| DELETE | `/api/v1/portfolio/{pid}/transactions/{tid}` | — |

Transaction body:

```json
{
  "symbol": "AAPL",
  "side": "BUY",
  "quantity": 10,
  "price": 100.0,
  "fees": 1.0,
  "trade_date": "2026-01-15",
  "note": "optional"
}
```

`side` is `BUY`, `SELL` or `DIVIDEND`. For `DIVIDEND`, `quantity` is shares and
`price` is dividend per share. Accounting uses weighted-average cost. An oversell
is clamped for accounting and reported in `warnings`.

Summary fields:

```json
{
  "summary": {
    "positions_count": 1,
    "cost_basis": 1010.0,
    "market_value": 0.0,
    "unrealized_pnl": null,
    "unrealized_pct": null,
    "realized_pnl": 0.0,
    "dividends": 0.0,
    "valuation_complete": false
  }
}
```

Without a price provider, `market_value` is `0`, P&L is `null`, and every open
position has an explicit `reason`. With a provider, allocation and unrealised
P&L are populated and labelled with the provider's data class.

---

## 9. Watchlists and alerts

| Method | Endpoint | Body |
|---|---|---|
| GET | `/api/v1/watchlists` | — |
| POST | `/api/v1/watchlists` | `{"name":"Semis"}` |
| DELETE | `/api/v1/watchlists/{wid}` | — |
| POST | `/api/v1/watchlists/{wid}/items` | `{"symbol":"NVDA","note":"optional"}` |
| DELETE | `/api/v1/watchlists/{wid}/items/{symbol}` | — |
| GET | `/api/v1/alerts` | — |
| POST | `/api/v1/alerts` | `{"symbol":"AAPL","kind":"price","direction":"above","threshold":200}` |
| DELETE | `/api/v1/alerts/{aid}` | — |
| POST | `/api/v1/alerts/evaluate` | `{}` |

`kind` is `price`, `change_percent` or `volume`. `change_percent` thresholds use
a fraction (`0.02` = 2%). Without a price provider, evaluation returns:

```json
{
  "available": false,
  "reason": "No price provider configured. Alerts require a quote feed.",
  "evaluated": 0,
  "triggered": []
}
```

Triggered alerts are deactivated (`active = 0`) and store `triggered_at` and
`last_value`.

---

## 10. Sources, health and cache

| Endpoint | Returns |
|---|---|
| `GET /api/v1/sources` | Full registry: status, enabled, auth, data class, rate limit, refresh, terms, notes. |
| `GET /api/v1/sources/status` | Provider health counters, last success/error, cache stats, selected price provider. |
| `GET /api/v1/sources/{source_id}` | One registry entry, or 404. |
| `GET /api/v1/cache/stats` | Total cache entries and entries by provider. |
| `POST /api/v1/cache/clear?provider=fred` | Clear all or one provider's cache. |

The `/sources` response includes:

```json
{
  "policy": {
    "only_enabled_sources_are_used": true,
    "prohibited_or_unverified_sources_are_forced_disabled": true,
    "public_reachability_is_not_a_licence": true
  }
}
```

---

## 11. Static UI

`GET /` serves `web/index.html`; `/css/*` and `/js/*` serve the no-build
frontend. The API and UI share the same origin, so no proxy is required.
