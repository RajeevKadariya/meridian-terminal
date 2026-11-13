# Storage and Data Schema

Meridian uses a single SQLite database in WAL mode. There is no account, no
server-side user, no telemetry and no external database requirement.

Default location:

```text
~/.local/share/meridian/meridian.db
```

Override with `MERIDIAN_DATA_DIR`. The directory is created on startup.

---

## 1. SQLite tables

The schema is created idempotently from `meridian/core/db.py` (`SCHEMA`). There is
no migration framework yet; `CREATE TABLE IF NOT EXISTS` is sufficient for v0.1.

### `http_cache`

SQLite-backed HTTP cache with TTL and stale-while-error support.

| Column | Type | Notes |
|---|---|---|
| `key` | TEXT PK | SHA-256 of provider + URL + request parameters. |
| `provider` | TEXT | Provider id, e.g. `fred`. |
| `url` | TEXT | Original URL. |
| `body` | TEXT | Raw response body. |
| `content_type` | TEXT | Upstream content type. |
| `status` | INTEGER | HTTP status of the cached response. |
| `fetched_at` | TEXT | ISO-8601 UTC. |
| `expires_at` | TEXT | ISO-8601 UTC. |
| `etag` | TEXT | Optional. |
| `last_modified` | TEXT | Optional. |

Indexes: `provider`, `expires_at`.

TTL categories (seconds, from `Settings.ttl`):

| Category | Default |
|---|---|
| `reference` | 604800 (7 d) |
| `symbol_directory` | 86400 |
| `company_profile` | 43200 |
| `financials` | 86400 |
| `filings` | 1800 |
| `insiders` | 21600 |
| `quotes` | 60 |
| `history` | 3600 |
| `macro` | 21600 |
| `fx` | 21600 |
| `news` | 300 |
| `yield_curve` | 21600 |

Semantics:

- fresh entry + no refresh → served from cache;
- expired entry + upstream success → replaced;
- expired entry + upstream failure + `allow_stale` → served with `stale=true`;
- 304 Not Modified → existing body refreshed;
- 401/403/404 → not retried and not served from stale cache for 404.

### `provider_health`

| Column | Type | Notes |
|---|---|---|
| `provider` | TEXT PK | Provider id. |
| `last_ok` | TEXT | Last successful request. |
| `last_error` | TEXT | Last error message, truncated to 500 chars. |
| `last_error_at` | TEXT | Timestamp. |
| `success_count` | INTEGER | Cumulative. |
| `error_count` | INTEGER | Cumulative. |

### `watchlists` / `watchlist_items`

```sql
watchlists(id, name UNIQUE, created_at)
watchlist_items(id, watchlist_id FK, symbol, note, added_at,
                UNIQUE(watchlist_id, symbol))
```

Deleting a watchlist cascades to its items.

### `portfolios` / `transactions`

```sql
portfolios(id, name UNIQUE, currency, created_at)

transactions(
  id, portfolio_id FK, symbol, side CHECK IN ('BUY','SELL','DIVIDEND'),
  quantity, price, fees, trade_date, note, created_at
)
```

Deleting a portfolio cascades to its transactions. Transaction `side` and
positive `quantity`/non-negative `price` are validated at the API layer.

### `alerts`

```sql
alerts(id, symbol, kind, threshold, direction, active, created_at,
       triggered_at, last_value, note)
```

`kind` is `price`, `change_percent` or `volume`. `direction` is `above` or
`below`. `active` is an integer boolean. A triggered alert stores `triggered_at`,
`last_value` and is set to `active = 0`.

### `screens`

```sql
screens(id, name UNIQUE, criteria TEXT (JSON), created_at)
```

Saving the same name updates the criteria.

### `settings`

```sql
settings(key TEXT PK, value TEXT)
```

Reserved for future user preferences. No secrets are stored here.

---

## 2. Domain models (Pydantic v2)

Defined in `meridian/core/models.py`.

### Provenance

```text
Provenance
  source_id: str
  source_name: str
  source_url: str | null
  retrieved_at: ISO-8601 UTC
  observed_at: ISO-8601 UTC | null
  data_class: DataClass
  freshness: fresh | stale | unknown
  delay_seconds: int | null
  transformations: list[str]
  notes: str | null
  upstream: str | null
```

### Field

```text
Field
  value: Any | null
  unit: str | null
  currency: str | null
  available: bool
  reason: str | null
  data_class: DataClass
  provenance: Provenance | null
```

Rule: `value` is present **or** `available=false` with a `reason`. A field is
never filled with a placeholder number.

### SectionStatus

```text
SectionStatus
  ok: bool
  partial: bool
  data_class: DataClass
  sources: list[str]
  errors: list[ProviderError]   # provider, message, retryable
  reason: str | null
  cached: bool
```

### Core entities

| Model | Purpose |
|---|---|
| `CompanyProfile` | SEC identity, exchange, sector, industry, HQ, website, LEI, former names. |
| `Quote` | Price, change, OHLC, previous close, volume, market cap, 52-week range, P/E, EPS, beta, quote time. |
| `OHLCVBar` | Date, open, high, low, close, volume. |
| `HistorySeries` | Bars + indicator map + status. |
| `IndicatorSeries` | Name + aligned values (nullable until enough observations). |
| `Financials` | Annual/quarterly `Statement` lists, period lists, status. |
| `Statement` / `StatementLine` / `StatementValue` | Standardized line items with period end, form, unit, value. |
| `Ratios` / `RatioValue` | Ratio key, label, `Field`, formula. |
| `Filing` | Accession, form, filing/report dates, description, items, XBRL flag, archive URL. |
| `InsiderTransaction` | Filing/transaction dates, owner, relationship, security, code, acquired/disposed, shares, price, shares after, URL. |
| `OwnershipFiling` | 13F/13D/13G metadata (not parsed holdings). |
| `NewsItem` | Id, title, URL, publisher, published time, short summary, category, symbols. |
| `EconomicSeries` | Id, name, units, frequency, points, source, data class, status. |
| `MarketIndex` | Name, value, change, percent change, history, observed time, source. |
| `StockFull` | Aggregated stock payload with per-section statuses and events. |
| `SearchResult` | Symbol, name, exchange, CIK, source, score. |

### Data classes

`realtime`, `delayed`, `eod`, `historical`, `regulatory`, `derived`,
`estimated`, `reference`, `unavailable`.

### Freshness

Computed from `observed_at` and a TTL: `fresh`, `stale` or `unknown`.

---

## 3. Derived data

Meridian computes these locally and labels them `derived`:

- **Financial ratios** from SEC XBRL facts: gross/operating/net margin, ROE, ROA,
  current ratio, debt/equity, revenue growth, EPS, and price-dependent ratios
  (unavailable without a quote).
- **Gross profit** = revenue − cost of revenue when not reported directly.
- **Free cash flow** = operating cash flow − capex.
- **Technical indicators** from OHLCV bars: SMA 20/50/200, EMA 20, RSI 14,
  MACD/signal/histogram, Bollinger upper/middle/lower, volume SMA 20, returns,
  annualised volatility, max drawdown.
- **Portfolio accounting**: weighted-average cost, cost basis, realised P&L,
  dividends, unrealised P&L and allocation (valuation only with a quote feed).
- **Next earnings estimate**: last 10-Q/6-K filing date + 91 days. Always labelled
  `estimated` with a note that it is a heuristic.

No derived value is presented as if it were reported by the company.

---

## 4. Backup and reset

Because everything is local SQLite:

```bash
# backup
cp ~/.local/share/meridian/meridian.db ~/meridian-backup-$(date +%F).db

# reset cache only (API)
curl -X POST http://127.0.0.1:8420/api/v1/cache/clear

# full reset (destroys portfolios, watchlists, alerts, screens)
rm ~/.local/share/meridian/meridian.db
```

WAL mode may leave `-wal` and `-shm` files; stop the server before copying the
database for a consistent backup, or use SQLite's online backup API.

---

## 5. Future migrations

For v0.2+, schema changes should add a `schema_version` table and ordered
migration functions. The current `SCHEMA` is intentionally small and
`CREATE TABLE IF NOT EXISTS`-based. No destructive migration is performed
automatically.
