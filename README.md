# Solana Autonomous Agent

Independent Solana market research and **paper trading only**. This repository is separate from the other trading projects. The agent discovers markets from multiple public feeds, normalizes data, scores candidates transparently, applies deterministic risk gates, validates quotes and prices, simulates fills, and stores its ledger in SQLite.

> **Safety:** live trading, wallet creation, private-key handling, transaction signing, and swap submission are intentionally absent. No profitability is claimed. The system is a research-grade paper-trading foundation, not a proven profitable strategy or trained predictive model.

## Windows quick start

From the repository folder, double-click `setup_windows.bat` once. It creates a Python 3.11 virtual environment, installs the project and development tools, creates `.env` from the example when needed, and runs the test suite.

Then double-click `start_paper_trader.bat`. This starts the paper-trading scan loop and the read-only dashboard in the same process. Open http://127.0.0.1:8765 in your browser. Keep the terminal window open; press Ctrl+C to stop the trader cleanly.

Equivalent PowerShell commands:

    py -3.11 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install --upgrade pip
    python -m pip install -e ".[dev]"
    Copy-Item .env.example .env
    pytest -q
    solana-agent --dashboard

The default paper balance is $100, the default position cap is 5% of starting balance per trade, and the default maximum is five open positions. SQLite state is stored in `data/agent.sqlite3`.

Run one scan with `solana-agent --once`. To serve only the dashboard in a separate terminal, use `solana-agent-dashboard` while the trader process is running.

## What's implemented

### 1. Market discovery
- DexScreener latest and recently updated token profiles, latest and top boosts, and community takeover feeds.
- Pair search for common Solana quote assets (SOL, USDC, USDT), plus batched token-pair lookup.
- Solana chain filtering, mint de-duplication, pair validation, and best-liquidity-pair selection per mint.
- Bounded concurrent pair-detail requests. Discovery is sampled coverage, **not every Solana token or every DEX pool**.

### 2. Data integrity and recovery
- Bounded HTTP retries, Retry-After, exponential backoff with jitter, and circuit-breaker behavior.
- Receipt timestamps and source provenance are retained. Stale or future-dated observations are excluded from trading decisions.
- Independent GeckoTerminal pool-price verification is enabled by default. Verification is rate-limited to one candidate per scan; if the secondary feed is unavailable or prices disagree, the candidate is rejected.
- Important limitation: DexScreener's pair response does not supply a reliable per-quote origin timestamp. The primary freshness check therefore measures local receipt age; the independent secondary check reduces, but does not eliminate, provider-data risk.

### 3. Durable paper account
- SQLite persists cash, positions, quantities, cost basis, entry/exit fees, lifetime realized P&L, daily realized P&L, decisions, observations, and trade events.
- Each trade event and its matching broker-state checkpoint are committed in one transaction.
- Restart recovery validates account state and accounting invariants. Corrupt or unsupported state fails closed rather than silently resetting to the starting balance.
- Equity is marked only when every open position has a fresh market observation.

### 4. Execution simulation
- Jupiter Swap API V2 GET /order is used as a **quote-only** read. The agent omits the taker, does not request a transaction, never signs, and never submits.
- Quote amount, output amount, route labels, price impact, provider, and timestamp are journaled. Excessive price impact, missing quote fields, or unavailable quote routes block entry.
- Entry simulation incorporates configured fees, configured slippage, and the quote's reported price impact.
- Limitation: sell-side route quotes, Token-2022 transfer-fee calculations, live transaction failures, MEV, and partial on-chain fills are not fully simulated. Exit marks use fresh market data with configured conservative fee/slippage assumptions.

### 5. Historical replay and learning research
- Timestamped, point-in-time market observations are retained for replay.
- solana-agent-research constructs forward-labelled samples and runs expanding-window threshold research with purged labels and a final untouched holdout.
- The research output is a **proposal only**; it does not change the running strategy. It reports out-of-sample performance against the deterministic baseline.
- This is not a trained neural network or an autonomous model promotion system. Automated deployment, drift rollback, and statistically robust multi-regime qualification remain future gates.

### 6. Dashboard and operations
- Read-only local dashboard for cash, equity (only with fresh marks), total P&L including fresh open-position marks, realized/daily P&L, positions, account equity history, trades, scored decisions, and per-provider request/retry/latency/circuit telemetry.
- Dashboard binds to loopback only by default and rejects public-interface binding.
- CI checks Python 3.11–3.13, lint, compile, automated tests, and coverage reporting.

## Database backups

Create a consistent SQLite backup while the trader is running:

    solana-agent-backup create
    solana-agent-backup create --output backups/before-settings-change.sqlite3

Verify a backup before relying on it:

    solana-agent-backup verify backups/agent-YYYYMMDD-HHMMSS.sqlite3

To restore, first stop the trader and every other process using the database. Then run:

    solana-agent-backup restore backups/agent-YYYYMMDD-HHMMSS.sqlite3 --confirm-agent-stopped --replace

Restore replaces the configured database file. Keep a separate copy of the current database before replacing it. The restore command requires explicit stopped-process confirmation and refuses to overwrite unless `--replace` is supplied.

## Research command

After collecting a useful history of observations:

    solana-agent-research --horizon-seconds 180

A small history returns an insufficient-data result. The research command does not update .env, strategy thresholds, or broker behavior.

## Quality checks

    ruff check .
    python -m compileall -q src tests
    pytest --cov=solana_agent --cov-report=term-missing

The test suite includes 1,500 parametrized validation cases and 10,000 deterministic paper-accounting round trips. These stress cases complement normal unit, integration, and recovery tests; they do not prove profitability or guarantee that external APIs will remain available.

## Known remaining limitations

- No exhaustive Solana-wide index, wallet/holder concentration analysis, mint/freeze authority checks, or full Token-2022 extension inspection.
- No exact provider-origin timestamp on DexScreener prices; only response receipt time is available.
- Jupiter quote validation is currently buy-side only. Sell exits use fresh market marks with configured conservative fee/slippage assumptions; they are not validated with a second sell-side route quote. Token-2022 transfer fees, live transaction failures, MEV, and partial on-chain fills are not reproduced.
- Research is threshold-selection over recorded market outcomes, not a validated predictive AI model. Promotion requires longer forward paper trials, regime testing, and review.
- No live execution or key handling exists in this repository. Any future live-trading release must be a separately reviewed, explicitly enabled project milestone.

## Engineering principles

- Risk gates are deterministic and cannot be bypassed by research output.
- Fail closed on invalid/stale data, missing quote validation, and corrupted account state.
- Decimal arithmetic for monetary values.
- No guaranteed-return claims.
- No live mode, signer, or private keys in source, tests, or runtime configuration.
