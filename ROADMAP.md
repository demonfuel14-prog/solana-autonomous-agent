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
- [ ] Clean install verified on Windows and Linux CI
- [ ] Durable open-position and account-state recovery

## Milestone 1 — Data integrity (required before calling this robust)
- [ ] Add second independent market-data source and reconcile conflicting quotes
- [ ] Retry budget, exponential backoff, jitter, circuit breaker, and rate-limit handling
- [ ] Feed freshness and stale-price protection for all open positions
- [ ] Broader market discovery than the latest token-profile feed
- [ ] Token metadata, mint/freeze authorities, Token-2022 extensions, holder concentration
- [ ] Persist observed quotes with timestamps and source provenance
- [ ] Historical dataset capture and deterministic replay

## Milestone 2 — Execution realism
- [ ] Jupiter read-only quote adapter
- [ ] Route impact, price impact, transfer-fee, and failed-route modeling
- [ ] Restart-safe positions, cash, and realized/unrealized P&L reconciliation
- [ ] Fault injection for partial fills, missing quotes, duplicate events, and timeouts

## Milestone 3 — Research and learning
- [ ] Point-in-time feature store and labeled outcomes
- [ ] Walk-forward and purged time-series validation
- [ ] Compare baseline against candidate strategies after all costs
- [ ] Promote only statistically supported out-of-sample improvements
- [ ] Drift monitoring and automatic rollback
- [ ] Do not let an LLM directly authorize orders; any AI proposal must pass deterministic risk gates

## Milestone 4 — Dashboard and operations
- [ ] Live health, data freshness, latency, rejected-signal, and error panels
- [ ] Equity and drawdown charts, open-position detail, and trade explanations
- [ ] Structured logs, metrics, backup, and recovery drills

## Milestone 5 — Optional live execution (separate release, not enabled)
- [ ] Independent security review and threat model
- [ ] Dedicated signer integration; secrets isolated from app config and logs
- [ ] Explicit user-controlled limits and kill switch
- [ ] Testnet/devnet and tightly capped canary only after extended paper validation
- [ ] Never auto-enable live mode from a config change

A milestone is not complete merely because code exists. Each requires tests, documented evidence, and review of failure modes.
