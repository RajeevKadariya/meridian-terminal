# Data Sources and Permissions

This document records **why** each source is enabled or disabled. The
machine-readable source of truth is
[`meridian/data/sources.json`](../meridian/data/sources.json); this page is the
human-readable companion.

> Public reachability is not a licence. A source is enabled only when its
> documented endpoint, terms and data class have been reviewed. Disabled and
> prohibited entries remain in the registry so the decision is auditable.

## 1. Verification method

For each candidate source we checked:

1. **Documentation** — is there a documented API/feed, or only a web page?
2. **Authentication** — is a key, account or paid entitlement required?
3. **Terms and robots rules** — do they permit automated access and
   redistribution of derived data?
4. **Reachability** — did a plain HTTPS request return data from the target
   environment without bypassing any control?
5. **Data class** — real-time, delayed, end-of-day, historical, regulatory,
   reference, derived or estimated.
6. **Rate limits** — what does the publisher state, and what conservative
   token bucket should we use?
7. **Attribution** — what source name, URL and upstream notice must be retained?

Only sources that passed are enabled. Sources that failed are recorded as
`CONDITIONAL`, `UNVERIFIED` or `PROHIBITED` and are forced disabled by the
registry.

## 2. Enabled by default (no key required)

| ID | Source | Data class | What Meridian uses | Rate limit | Refresh | Terms |
|---|---|---|---|---|---|---|
| `sec_edgar` | U.S. SEC EDGAR | regulatory | Company submissions, XBRL company facts, filings, Form 4 XML, ownership filing lists | 8 req/s | 12 h | [SEC developer FAQ](https://www.sec.gov/os/webmaster-faq#developers) |
| `nasdaq_trader` | Nasdaq Trader Symbol Directory | reference | Listed symbols, names, exchange, ETF/test flags | 2 req/s | 24 h | [Nasdaq Trader terms](https://www.nasdaqtrader.com/Trader.aspx?id=Terms) |
| `fred` | FRED, Federal Reserve Bank of St. Louis | eod / historical | Index levels (EOD), policy and market rates, U.S. macro series, FX series | 4 req/s | 6 h | [FRED legal](https://fred.stlouisfed.org/legal/) |
| `world_bank` | World Bank Open Data | historical | GDP growth and inflation indicators | 4 req/s | 24 h | [World Bank terms](https://www.worldbank.org/en/about/legal/terms-of-use) |
| `dbnomics` | DBnomics | historical | IMF/OECD/Eurostat series via one aggregator | 4 req/s | 24 h | [DBnomics terms](https://db.nomics.world/terms) |
| `bls` | U.S. Bureau of Labor Statistics | historical | Labour dashboard (unemployment, payrolls, CPI) | 2 req/s | 24 h | [BLS terms](https://www.bls.gov/developers/terms_of_service.htm) |
| `us_treasury` | U.S. Department of the Treasury | eod | Official daily par yield curve | 2 req/s | 6 h | [Treasury terms](https://www.treasury.gov/about/legal/Pages/terms-of-use.aspx) |
| `frankfurter` | Frankfurter (ECB reference rates) | eod | Daily EUR-based FX reference rates | 4 req/s | 6 h | [Frankfurter](https://www.frankfurter.app/) |
| `ecb` | European Central Bank Data Portal | historical | Euro-area SDMX series | 3 req/s | 24 h | [ECB site terms](https://www.ecb.europa.eu/services/using-our-site/html/index.en.html) |
| `rss_news` | Curated public RSS feeds | historical | Headlines and short summaries only | 10 req/2 s global, 1 req/2 s per host | 5 min | Each publisher |

### Notes on enabled sources

- **SEC EDGAR** requires a descriptive `User-Agent` containing a contact. Set
  `MERIDIAN_CONTACT`. The client stays below the commonly cited 10 req/s
  fair-access ceiling. We use documented `data.sec.gov` and
  `www.sec.gov/Archives` endpoints only.
- **Nasdaq Trader** documents an FTP host that was unreachable from the build
  environment. We use the documented HTTPS mirror. This is a symbol directory,
  not a quote feed.
- **FRED** is accessed through its keyless CSV graph endpoint. The FRED JSON API
  requires a key and is not used. FRED aggregates third-party series; some
  series carry upstream copyright. Meridian preserves the series id and source
  name. FRED values are **not real-time**.
- **BLS** v2 works without a key at reduced limits. `BLS_API_KEY` is optional
  and only raises the quota.
- **Treasury** yields are official end-of-day par yields, not live tradeable
  quotes.
- **Frankfurter / ECB** rates are daily reference rates, not live FX.
- **RSS news** stores metadata and short summaries only, always links to the
  publisher, and never reproduces full article text. Feeds are listed in
  [`meridian/data/news_feeds.json`](../meridian/data/news_feeds.json).

## 3. Optional keyed price providers

These are disabled unless the corresponding environment variable is set. They
are the only sources that can provide equity quotes, historical OHLCV, charts,
portfolio valuation and price alerts in this release.

| ID | Source | Env key | Data class | Default rate limit | Notes |
|---|---|---|---|---|---|
| `finnhub` | Finnhub | `FINNHUB_API_KEY` | delayed | 30 req/min | Preferred when multiple keys exist. Free tier is delayed. |
| `twelvedata` | Twelve Data | `TWELVEDATA_API_KEY` | delayed | 8 req/min | Free tier is delayed. |
| `alphavantage` | Alpha Vantage | `ALPHAVANTAGE_API_KEY` | delayed | 5 req/min | Free tier is delayed/EOD. |

The UI never labels a free-tier quote as real-time. `MERIDIAN_PRICE_PROVIDER`
can force one provider when several keys are configured.

## 4. Disabled, conditional, unverified and prohibited

These entries remain in the registry and are **never instantiated as enabled
providers**.

| ID | Source | Status | Reason |
|---|---|---|---|
| `stooq` | Stooq | CONDITIONAL | The CSV endpoint returns a JavaScript proof-of-work challenge. Solving or bypassing it would evade an access control. Collector disabled. |
| `coingecko` | CoinGecko | UNVERIFIED | TLS handshake failed from the build environment; reachability and terms not confirmed. No collector enabled. |
| `earningstape` | EarningsTape | CONDITIONAL | No stable documented endpoint verified. Guessing API paths is prohibited. |
| `yahoo_finance` | Yahoo Finance | PROHIBITED | Terms restrict automated collection and redistribution. No browser automation, crumb workarounds or undocumented endpoints. |
| `tradingview` | TradingView | PROHIBITED | No hidden chart endpoints, websockets or page scraping. |
| `stockanalysis` | StockAnalysis | PROHIBITED | Explicit restrictions on scraping and programmatic redistribution. |
| `google_finance` | Google Finance | PROHIBITED | Terms restrict copying, storing, reprocessing and redistribution. |
| `stockcharts` | StockCharts | PROHIBITED | No collector. |
| `nasdaq_web` | Nasdaq.com public web pages | UNVERIFIED | Public web pages are not a documented free quote API. |
| `marketwatch` | MarketWatch | UNVERIFIED | No collector. |
| `finviz` | Finviz | UNVERIFIED | Terms, robots rules and redistribution permissions not reviewed. |
| `spglobal` | S&P Global Market Intelligence | UNVERIFIED | Licensed product; no entitlement. |

### Policy enforcement

`ProviderRegistry` forces `enabled = false` for any `PROHIBITED` or `UNVERIFIED`
entry at startup and `assert_no_prohibited_enabled()` fails closed. The HTTP
client does not retry 401/403 responses and never rotates identities, proxies or
headers to evade a limit.

## 5. News feed list

Enabled feeds are curated in
[`meridian/data/news_feeds.json`](../meridian/data/news_feeds.json). Each entry
has an id, publisher, URL, category and per-host delay. Disabled feeds include a
`disabled_reason`.

Current feeds include SEC press releases, the Federal Reserve, the ECB, BBC
Business, WSJ Markets, CNBC (two feeds), Seeking Alpha and MarketWatch. The
Nasdaq Markets feed is disabled after repeated timeouts in the test
environment; it can be re-enabled after verification.

## 6. Attribution and redistribution

- SEC filings and XBRL facts are U.S. government works, but always link to the
  original EDGAR archive.
- FRED series may carry third-party copyright. Preserve the source name, series
  id and observation date. Do not imply FRED endorses Meridian.
- World Bank data is generally CC BY 4.0; check individual indicators.
- DBnomics, BLS, Treasury, ECB and Frankfurter each have their own terms. The
  registry stores the terms URL for every entry.
- News: metadata and short summaries only; full text remains with the publisher.

This document is engineering research, **not legal advice**. Review upstream
terms before redistributing data or running a public service.
