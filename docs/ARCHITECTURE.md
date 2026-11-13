# Architecture

## 1. System overview

```
┌─────────────────────────────────────────────────────────────────────┐
│ Browser — static SPA (vanilla ES modules, SVG charts)               │
│ command bar · workspace panels · tables · charts · local settings    │
└───────────────────────────────┬─────────────────────────────────────┘
                                │ JSON / REST (localhost only)
┌───────────────────────────────▼─────────────────────────────────────┐
│ FastAPI application (meridian.main)                                 │
│                                                                     │
│  API layer (meridian.api.*)                                         │
│    market · stocks · economics · news · screener · portfolio        │
│    watchlists · alerts · sources                                    │
│                                                                     │
│  Aggregation layer (core/aggregator.py)                             │
│    partial success · section status · source attribution            │
│                                                                     │
│  Provider adapters (providers/*.py)                                 │
│    sec_edgar · nasdaq_trader · fred · world_bank · dbnomics         │
│    bls · us_treasury · frankfurter · ecb · rss_news                 │
│    optional: alphavantage · finnhub · twelvedata                    │
│                                                                     │
│  Cross-cutting (core/)                                              │
│    http client · rate limiter · retry/backoff · SQLite cache        │
│    normalization · provenance · indicators · errors                 │
│                                                                     │
│  Storage (core/db.py) — SQLite WAL                                  │
│    http_cache · watchlists · portfolios · transactions · alerts     │
│    screens · settings · provider_health                             │
└─────────────────────────────────────────────────────────────────────┘
                                │ HTTPS
┌───────────────────────────────▼─────────────────────────────────────┐
│ Public, documented upstreams (no mandatory keys)                    │
│ SEC EDGAR · Nasdaq Trader · FRED · World Bank · DBnomics · BLS      │
│ US Treasury · ECB · Frankfurter · curated RSS feeds                 │
└─────────────────────────────────────────────────────────────────────┘
```

## 2. Layer responsibilities

### API layer
Thin. Validates input, resolves symbols, calls the aggregator or a repository,
and returns Pydantic models. No provider-specific logic.

### Aggregation layer
`StockAggregator` builds a `StockFull` object by calling independent provider
methods concurrently with `asyncio.gather`. Each call is wrapped so a provider
exception becomes a section status instead of aborting the response. Each
section carries `status`, `sources`, `errors`, and `data_class`.

### Provider layer
Every adapter implements a small subset of:

```python
async def get_company_profile(symbol) -> CompanyProfile
async def get_quote(symbol) -> Quote
async def get_historical_prices(symbol, period) -> HistorySeries
async def get_financial_statements(symbol) -> Financials
async def get_company_filings(symbol, limit) -> list[Filing]
async def get_insider_transactions(symbol, limit) -> list[InsiderTransaction]
async def get_economic_data(series_id) -> EconomicSeries
```

Adapters declare `capabilities`, `requires_key`, `data_class`, and a rate-limit
policy. The registry refuses to instantiate disabled sources.

### Cross-cutting
- **HTTP:** one `httpx.AsyncClient`; per-provider token-bucket limiter; retries
  on 408/425/429/5xx with exponential backoff and jitter; descriptive
  User-Agent; timeouts.
- **Cache:** SQLite-backed key/value cache with per-category TTL and
  stale-while-error fallback. The cache is read from SQLite on each request;
  the small row size keeps this cheap and avoids cross-process staleness.
- **Normalization:** providers return domain models; `Field` wraps scalar
  values with unit, currency, provenance, data class, freshness.
- **Indicators:** pure Python (SMA, EMA, RSI, MACD, Bollinger, returns,
  volatility, drawdown) so there is no pandas/numpy runtime dependency.

## 3. Data classification

| Class | Meaning |
|---|---|
| `realtime` | Source explicitly states real-time. Not currently used by any default provider. |
| `delayed` | Source states a delay. Requires `delay_seconds` and an exchange timestamp. |
| `eod` | End-of-day observation (e.g. FRED daily index close). |
| `historical` | Time series / past observations. |
| `regulatory` | SEC filings and XBRL facts. |
| `derived` | Computed by this application; formula recorded in provenance. |
| `estimated` | Model/heuristic estimate; clearly labelled. |
| `unavailable` | Not obtainable from an enabled source. Includes a reason. |

A helper `classify_freshness()` converts retrieval time and observation time to
`fresh`, `stale`, or `unknown`. UI badges are driven by these values.

## 4. Provenance contract

Every important field is shaped as:

```json
{
  "value": 478834000000,
  "unit": "USD",
  "currency": "USD",
  "data_class": "regulatory",
  "available": true,
  "reason": null,
  "provenance": {
    "source_id": "sec_edgar",
    "source_name": "SEC EDGAR",
    "source_url": "https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json",
    "retrieved_at": "2026-11-07T16:30:00Z",
    "observed_at": "2026-09-26",
    "freshness": "fresh",
    "transformations": ["tag:RevenueFromContractWithCustomerExcludingAssessedTax"],
    "notes": null
  }
}
```

Missing data is never invented. It is returned as `available: false` with a
human-readable `reason`.

## 5. Caching

| Category | Default TTL | Rationale |
|---|---|---|
| ticker universe / symbol directory | 24 h | Changes rarely |
| company profile / submissions | 12 h | Filings change during the day |
| company facts (XBRL) | 24 h | Quarterly cadence |
| filings list | 30 min | New filings appear during the day |
| insider transactions | 6 h | Form 4 cadence |
| quotes | 60 s (provider permitting) | Never below provider limit |
| history | 1 h | Daily bars |
| macro series | 6 h | Low frequency |
| news | 5 min | RSS feeds |
| static reference | 7 d | Indicators catalogue |

`?refresh=true` bypasses cache but still passes through the provider rate
limiter. There is no cache-bypass path that can exceed upstream limits.

## 6. Storage

SQLite in WAL mode at `MERIDIAN_DATA_DIR/meridian.db`. Schema in
`docs/SCHEMA.md`. No cloud account, no telemetry, no portfolio transmission.

## 7. Security posture

- Binds to `127.0.0.1` by default.
- CORS restricted to the configured local origin.
- Input validation: ticker regex, length limits, whitelisted sort/filter keys.
- Optional `MERIDIAN_API_TOKEN` for users who deliberately expose the service.
- No credentials in source; optional provider keys come from environment.
- HTML from RSS is stripped and escaped; article bodies are never stored.
- All SQL uses parameterized queries.

## 8. Extensibility

Add a provider by:

1. Creating `meridian/providers/my_provider.py` implementing `Provider`.
2. Adding an entry to `meridian/data/sources.json` with status, categories,
   rate limit, TTL and `enabled`.
3. Registering the class in `meridian/providers/registry.py`.
4. Adding a fixture and unit test.

The provider registry, API, and UI pick it up automatically. This is the same
extension seam OpenBB uses, implemented independently.

## 9. Known constraints

- No default real-time quote feed. Index data from FRED is EOD.
- Sector performance, gainers/losers, market breadth, and most-active lists
  require a quote feed and are returned as `unavailable` unless a price
  provider is configured.
- Institutional holdings are exposed as a filing list; parsed 13F portfolios are
  a roadmap item.
- Economic calendar requires a keyed FRED releases endpoint or a reviewed public
  calendar source; currently unavailable.
