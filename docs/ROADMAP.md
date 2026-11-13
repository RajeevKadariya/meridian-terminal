# Roadmap

Meridian is intentionally narrow in v0.1: public data, honest provenance, no
evasion. This roadmap lists work that can be added **without** violating that
contract.

## v0.1 — current

- [x] Reference-project research and licence review
- [x] Provider registry with forced-disabled prohibited/unverified sources
- [x] SEC EDGAR profiles, XBRL financials, ratios, filings, Form 4 insiders
- [x] Nasdaq Trader symbol directory and reference screener
- [x] FRED, World Bank, DBnomics, BLS, Treasury, Frankfurter, ECB economics
- [x] Curated RSS news with metadata-only storage
- [x] Partial-success aggregation with per-section status and provenance
- [x] SQLite cache, token-bucket rate limiting, retries and stale fallback
- [x] Local portfolio, watchlists, alerts and saved screens
- [x] No-build web terminal with SVG charts and command routing
- [x] Offline test suite (mocked HTTP, synthetic fixtures)
- [x] Docker, install script, systemd guidance

## v0.2 — depth and reliability

- [ ] **Parsed institutional holdings** from 13F information tables, with
  provenance and a clear "as filed" caveat.
- [ ] **Earnings calendar** only from a source whose terms explicitly permit
  automated access. No guessed or hidden endpoints.
- [ ] **Provider circuit breakers**: open after repeated failures, half-open
  probes, surfaced in `/sources/status`.
- [ ] **Per-provider request budgets** and a visible quota dashboard.
- [ ] **Better FRED scheduling**: batch or parallelise series fetches while
  respecting the configured bucket; reduce cold market-overview latency.
- [ ] **Streaming/SSE** for long-running refreshes so the UI can show progress.
- [ ] **Schema versioning and migrations** (`schema_version` table).
- [ ] **Structured logging** with request ids and provider timings.

## v0.3 — research workflow

- [ ] Saved workspaces and multi-panel layouts.
- [ ] Export to CSV/JSON/PDF with provenance footers.
- [ ] Notes and annotations attached to symbols and filings.
- [ ] Compare against a benchmark using historical prices from a permitted
  provider.
- [ ] Portfolio performance time series and contribution analysis.
- [ ] Corporate actions (splits/dividends) from a permitted source.
- [ ] Full-text search across locally cached filings (respecting SEC terms).
- [ ] Keyboard command history and aliases.

## v0.4 — deployment and scale

- [ ] Optional PostgreSQL backend behind the existing repository boundary.
- [ ] Optional read-only public deployment mode with API tokens and rate limits.
- [ ] Multi-user separation without changing the local-first default.
- [ ] Prometheus metrics endpoint.
- [ ] Packaged `.deb` / `.rpm` and a signed container image.
- [ ] ARM64 image.

## Ideas under evaluation (not committed)

- A TUI client using the same REST API.
- A plugin API for third-party providers that enforces the registry policy.
- Crypto data **only** from a source with clear terms and stable TLS.
- Options data **only** from a documented, permitted source. Most free options
  feeds are delayed or restricted; do not assume.

## Explicit non-goals

- Real-time exchange feeds without a licensed provider.
- Paywall, login, CAPTCHA or proof-of-work bypasses.
- Scraping sites that prohibit automated access.
- Identity/proxy rotation or rate-limit evasion.
- Fabricating missing values, estimates or headlines.
- Copying another terminal's proprietary command syntax, trade dress or code.
- Investment advice or trade execution.

## Contribution rules

1. Every new source needs a `meridian/data/sources.json` entry with status,
   documentation URL, terms URL, auth requirement, data class and rate limit.
2. A source classified `PROHIBITED` or `UNVERIFIED` must remain disabled.
3. Providers return domain models with provenance; no raw dicts leaking to the
   API.
4. Tests must not call the network. Use fixtures and `httpx.MockTransport`.
5. Failures must degrade to explicit unavailable status, not invented data.
6. Update `docs/DATA_SOURCES.md`, `docs/API.md` and `docs/SCHEMA.md` when the
   contract changes.
