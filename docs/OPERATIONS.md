# Operations guide

## Start the agent and dashboard

1. Activate the project virtual environment.
2. Install the project: pip install -e ".[dev]".
3. Copy .env.example to .env and review risk limits.
4. Run solana-agent --dashboard.
5. Open http://127.0.0.1:8765 locally.
6. Stop with Ctrl+C. SQLite state is stored under data/.

The dashboard is read-only and binds to loopback. Do not expose it to the internet.

## Run one scan

solana-agent --once

The CLI writes a JSON result. A rejected quote or unavailable independent price source is a safe no-entry outcome, not a signal to use an optimistic synthetic fill.

## Run research

solana-agent-research --horizon-seconds 180

Allow a useful history of time-stamped observations to accumulate. The tool derives outcomes using future observations only as labels; entry features are generated from the entry-time snapshot. It does not promote or edit strategies.

## Verify the environment

    ruff check .
    python -m compileall -q src tests
    pytest --cov=solana_agent --cov-report=term-missing

GitHub Actions runs the same checks for Python 3.11, 3.12, and 3.13.

## State and recovery

- The default database is data/agent.sqlite3.
- Trade rows and matching account-state checkpoints commit in a single SQLite transaction.
- Keep the database file and its WAL/SHM sidecars together while the agent is running.
- Stop the process before copying the database for a backup.
- A corrupt or unknown-version account state is a hard startup error. Do not delete the database to fix it; preserve a copy and investigate the journal.
- The agent validates that cash plus open-position cost basis reconciles to starting balance plus realized P&L.

## Safety and provider behavior

- Live mode is rejected by configuration validation.
- Jupiter quote requests omit a taker and do not obtain a transaction.
- GeckoTerminal verification is throttled and one candidate is checked per scan.
- Missing quote fields, missing verification prices, provider errors, excessive price impact, stale market observations, or conflicting prices block new entries.
- The current primary provider does not expose a reliable source timestamp on its pair price; local receipt time is not equivalent to an on-chain quote timestamp.
