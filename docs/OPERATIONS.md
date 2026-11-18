# Operations guide

## Start the agent and dashboard

On Windows, run `setup_windows.bat` once, then run `start_paper_trader.bat`. The start script launches the scanner loop and read-only dashboard in one process. Open http://127.0.0.1:8765 locally and keep the terminal window open. Stop with Ctrl+C.

Manual setup is also supported:

1. Create and activate a Python 3.11 virtual environment.
2. Install with `python -m pip install -e ".[dev]"`.
3. Copy `.env.example` to `.env` and review the paper risk limits.
4. Run `solana-agent --dashboard`.
5. Open http://127.0.0.1:8765 locally.

The dashboard is read-only and binds to loopback. Do not expose it to the internet. `solana-agent-dashboard` starts only the dashboard; it does not run the trading scanner.

## Run one scan

solana-agent --once

The CLI writes a JSON result. A rejected quote or unavailable independent price source is a safe no-entry outcome, not a signal to use an optimistic synthetic fill.

## Back up and restore state

Create a consistent online backup using SQLite's backup API:

    solana-agent-backup create
    solana-agent-backup verify backups/agent-YYYYMMDD-HHMMSS.sqlite3

Before restoring, stop the trader and all other processes using the database. Then restore with both explicit confirmations:

    solana-agent-backup restore backups/agent-YYYYMMDD-HHMMSS.sqlite3 --confirm-agent-stopped --replace

The restore tool verifies SQLite integrity and the expected schema before atomically replacing the configured database. It refuses to overwrite without `--replace` and refuses restore when SQLite WAL/SHM sidecars remain next to the target. Preserve a copy of the old database before restore.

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
- The dashboard reports per-provider logical requests, HTTP attempts, retries, successes, failures, last error, average latency, and circuit state. Counters are in-memory and cumulative since process start; they are diagnostics, not a guarantee of data quality.
- The current primary provider does not expose a reliable source timestamp on its pair price; local receipt time is not equivalent to an on-chain quote timestamp.
