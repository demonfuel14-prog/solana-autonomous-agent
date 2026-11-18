# Roadmap and release gates

## Milestone 0 — Safe paper-trading foundation
- [x] Separate project and package layout
- [x] Public Solana token-profile discovery and pair normalization
- [x] Validated market models and deterministic baseline scoring
- [x] Position sizing, open-position cap, liquidity cap, daily realized-loss gate
- [x] Paper broker with explicit fee and slippage assumptions
- [x] Entry cost basis includes buy fee; realized P&L includes both entry and exit fees
- [x] SQLite decision and trade journal
- [x] Live mode rejected; no wallet or signer code
- [x] Unit tests, property-style tests, CI workflow
- [x] Clean install and test suite verified in Windows and Linux CI (Python 3.11–3.13)
- [x] Durable open-position and account-state recovery

## Milestone 1 — Data integrity
- [x] Multiple DexScreener discovery feeds and pair-search discovery
- [x] Retry budget, exponential backoff, jitter, circuit breaker, and rate-limit handling
- [x] Local receipt freshness checks and fail-closed handling of stale position prices
- [x] Independent GeckoTerminal candidate price cross-check (rate-limited)
- [x] Broader discovery than the latest token-profile feed; coverage remains sampled
- [ ] Token metadata, mint/freeze authorities, Token-2022 extensions, holder concentration
- [x] Persist observed quotes with timestamps and source provenance (provider receipt time)
- [x] Historical market observation capture and deterministic replay input

## Milestone 2 — Execution realism
- [x] Jupiter Swap V2 read-only quote adapter (buy-side quote preview)
- [x] Route labels and price impact are recorded; high-impact or unavailable quotes block entry
- [ ] Sell-side route quotes, transfer-fee modeling, and complete route-level cost accounting
- [ ] Failed/partial on-chain transaction and MEV simulation
- [x] Restart-safe positions, cash, realized/unrealized marking, and account reconciliation
- [x] Fault injection for quote failures and atomic journal checkpoint rollback

## Milestone 3 — Research and learning
- [x] Point-in-time market observation store and forward-labelled replay samples
- [x] Expanding-window walk-forward validation with label purging and final untouched holdout
- [x] Compare candidate score thresholds with fixed baseline after modeled fees/slippage
- [ ] Extended out-of-sample paper trial across multiple market regimes
- [ ] Promotion only after statistically supported performance and risk review
- [ ] Drift monitoring and automatic rollback
- [x] Research output cannot modify strategy or bypass deterministic risk controls

## Milestone 4 — Dashboard and operations
- [x] Read-only dashboard for account health, positions, decisions, trades, equity history, and fresh-mark total P&L
- [x] Per-provider request, retry, success/failure, average-latency, last-error, and circuit-state dashboard panel
- [ ] Stale-price and per-reason reject-rate panels
- [x] Equity history and ledger-backed cash/P&L snapshots
- [x] SQLite backup, integrity/schema verification, and guarded atomic restore commands
- [ ] Scheduled recovery drills and automated account-ledger reconciliation of backup contents
- [x] Local-only dashboard binding and operational quick-start documentation

## Milestone 5 — Optional live execution (separate release, not enabled)
- [ ] Independent security review and threat model
- [ ] Dedicated signer integration; secrets isolated from app config and logs
- [ ] Explicit user-controlled limits and kill switch
- [ ] Testnet/devnet and tightly capped canary only after extended paper validation
- [ ] Never auto-enable live mode from a config change

A milestone is not complete merely because code exists. Each requires tests, documented evidence, and review of failure modes. Current status is a significantly expanded paper-trading and research system, not a proven profitable trader.
