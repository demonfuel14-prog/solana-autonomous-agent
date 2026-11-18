# Engineering audit and acceptance gates

**Scope:** demonfuel14-prog/solana-autonomous-agent only. Paper trading only. The existing ai-meme-coin-sniper and Ai-crypto-trader repositories are explicitly out of scope.

## Baseline audit (2026-11-18)

The current source is a useful paper-trading scaffold, but these gaps are visible in source inspection:
- Discovery starts from DexScreener's latest token-profile feed and performs one pair-detail request per mint sequentially. This is neither broad Solana market coverage nor a scalable scanner.
- The HTTP client has no explicit retry budget, exponential backoff, jitter, circuit breaker, request pacing, or structured source-health state.
- Market observations use local model construction time; source quote time and provenance are not retained. A successful HTTP response is not proof that a price is fresh.
- The engine silently skips open-position exit evaluation when a mint is absent from the current scan. There is no independent position-price feed or explicit stale-price state.
- SQLite journals decisions and fills, but open positions, cash, realized P&L, and broker state are in memory. A restart cannot reconstruct the account from an authoritative snapshot.
- Broker mutation and journal insertion are separate operations. A process crash between them can leave memory and the journal inconsistent.
- Paper execution applies fixed fee and slippage percentages. It does not consume route quotes, model route depth/price impact, or explicitly model failed/partial execution.
- There is no historical point-in-time feature store, replay engine, strategy comparison harness, or out-of-sample promotion gate.
- The current CLI is a JSON loop, not an operator dashboard with health, freshness, equity, drawdown, and strategy observability.

These are engineering findings from source inspection, not claims about live profitability.

## Workstream 1 — Market discovery
### Required design
- Use multiple discovery paths (token profiles, boosted/trending tokens, and query-based pair search) with bounded concurrency and request pacing.
- Normalize sources into one validated market model with source/provenance metadata.
- Deduplicate by mint and pair address without discarding useful pair-level liquidity/route information.
- Apply explicit Solana chain, mint, quote-asset, liquidity, volume, age, and metadata-risk filters.
- Treat discovery coverage as sampled coverage, never as all Solana tokens.
### Release gates
- Fixture tests for every source schema, malformed payloads, empty responses, duplicate mints/pairs, and cross-chain contamination.
- Deterministic tests proving bounded concurrency and request budgets.
- Integration smoke tests against public endpoints, separated from deterministic CI.
- Metrics for unique mints, pairs, source contribution, failures, and coverage limitations.

## Workstream 2 — Market-data integrity and recovery
### Required design
- Add retryable transport/status classification, bounded exponential backoff with jitter, Retry-After support, and a circuit breaker.
- Preserve source timestamps and local receipt timestamps independently.
- Reject stale, future-dated, non-finite, zero, and implausible observations; never substitute a fresh local timestamp for a missing source timestamp.
- Add an independent quote source and explicit disagreement thresholds. If sources disagree or are stale, do not trade or mark positions at a fabricated price.
- Keep last-known-good observations for diagnostics only; never use them for new entries when stale.
### Release gates
- Fault-injection tests for timeouts, connection resets, 429, 5xx, malformed JSON, stale quotes, future timestamps, source disagreement, and circuit recovery.
- Property tests for freshness and price sanity boundaries.
- No entry or exit decision may rely on an expired observation.

## Workstream 3 — Durable account state and restart recovery
### Required design
- Persist account cash, open positions, cost basis, entry fees, realized P&L, daily risk state, and event sequence.
- Commit broker state transitions and corresponding journal events atomically.
- On startup, rebuild state from a versioned snapshot plus ordered events and verify invariants.
- Detect duplicate/replayed events and incomplete/corrupt state; fail closed rather than silently resetting balances.
- Provide backup, restore, and recovery-drill commands.
### Release gates
- Crash injection before, during, and after every state transition.
- Restart tests after buy, partial sell, full sell, and multiple positions.
- Idempotency tests for duplicate event delivery.
- Ledger reconciliation: cash plus marked positions equals equity, and realized P&L equals closed-trade net proceeds minus complete cost basis.

## Workstream 4 — Execution realism
### Required design
- Add read-only Jupiter quote integration; no signing or swap submission.
- Record quote input/output amounts, route plan, context slot, quote time, price impact, and threshold failures.
- Model transfer fees, route impact, slippage, priority fee estimates, failed routes, and partial fills conservatively.
- Require quote freshness and minimum output constraints before a simulated fill.
- Keep a deterministic fallback model only for offline tests, clearly labeled synthetic.
### Release gates
- Golden fixtures for route responses and edge cases.
- Tests for stale quotes, price impact caps, transfer-fee tokens, no-route results, partial fills, and quote changes between decision and simulated execution.
- Compare simulated fills with subsequently observed market prices; report error distributions.

## Workstream 5 — Historical replay and learning
### Required design
- Store point-in-time features with source timestamps and immutable provenance.
- Build deterministic event replay with no future-data leakage.
- Compare the fixed baseline with candidate strategies after all modeled costs.
- Use chronological walk-forward evaluation, purging/embargo where labels overlap, and a final untouched holdout.
- Track drawdown, expectancy, profit factor, turnover, fees, sample size, confidence intervals, and regime sensitivity.
- Promote a candidate only when it beats the baseline out of sample and passes risk constraints; automatically roll back on drift.
- AI/LLM outputs may propose research hypotheses but must never bypass deterministic risk gates.
### Release gates
- Synthetic datasets with known outcomes and leakage traps.
- Reproducibility tests across repeated runs.
- Tests proving the holdout is never used for tuning.
- No profitability claim without a sufficiently large, documented, out-of-sample paper record.

## Workstream 6 — Dashboard and operations
### Required design
- Show scanner coverage, source health, quote freshness, API latency/errors, and rejected-signal reasons.
- Show cash, equity, realized/unrealized P&L, fees, drawdown, positions, and trade history.
- Show strategy version, learning status, sample sizes, validation results, and rollback state.
- Add structured logs, health endpoints, database backup status, and recovery-drill results.
### Release gates
- UI tests for empty, degraded, stale-data, and normal states.
- Dashboard values reconciled against the ledger.
- No dashboard panel may imply a stale mark is current.
- Operational runbook for start, stop, backup, restore, and incident handling.

## Global safety and quality gates
- Paper mode remains the only supported mode. No private keys, wallet signing, or live swap submission.
- Every workstream lands in small reviewed commits on this branch; main is not modified directly.
- CI must run supported Python versions, unit/property tests, lint, type checks, and coverage.
- Add deterministic stress/fault suites. Report exact test counts and commands; never describe unexecuted tests as passing.
- A passing test suite, high coverage, or successful startup is not evidence of profitability.
- Completion requires code, tests, CI evidence, documentation, and review of known limitations for each workstream.