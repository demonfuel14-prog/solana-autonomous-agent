# Solana Autonomous Agent

Independent Solana market analysis and **paper trading**. This project does not copy wallets or depend on influencer addresses. It discovers candidate markets from public DEX data, scores them transparently, applies portfolio risk limits, simulates execution costs, and journals decisions and trades.

> **Safety:** live trading and private-key handling are intentionally absent. No profitability is claimed. Paper results are hypotheses until validated against realistic fills, outages, token restrictions, liquidity changes, MEV, and out-of-sample data.

## Windows quick start

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
Copy-Item .env.example .env
pytest -q
solana-agent --once
```

Run continuously with `solana-agent`; stop with Ctrl+C. Default starting paper balance is $100. SQLite state is stored in `data/agent.sqlite3`.

## Decision pipeline

1. Discover token profiles and DEX pairs through the public DexScreener API.
2. Normalize market data into validated decimal/timestamp models.
3. Reject insufficient liquidity/volume, invalid prices, young pairs, and extreme sell pressure.
4. Score liquidity, activity, momentum, order flow, and pair age.
5. Consider only entries above the configured score threshold.
6. Apply per-position, open-position, cash, and daily-loss limits.
7. Simulate fees/slippage and manage stop-loss/take-profit exits.
8. Persist decisions and fills in SQLite.

## Current limitations

- DexScreener's latest token-profile feed is not a complete Solana-wide market index.
- The scorer is a deterministic baseline, not a trained predictive model. There is no self-modifying strategy or validated AI prediction model yet.
- Open positions are currently in memory during a run; restart recovery/reconciliation remains to be implemented.
- Paper fills use a fixed fee/slippage model, not live route quotes or transaction simulation.
- No live swap execution, wallet generation, signing, or secret storage exists.

## Configuration and tests

Environment variables use the `SOLANA_AGENT_` prefix. See `.env.example`. Mode is locked to `paper`; attempts to select another mode fail closed.

```powershell
pytest -q
pytest --cov=solana_agent --cov-report=term-missing
ruff check .
mypy src
```

## Principles

- No wallet copying.
- No live trading by default and no private keys in source, logs, or `.env`.
- Decimal arithmetic for money and explicit finite-value checks.
- Fail closed on invalid prices and risk limits.
- No guaranteed-return claims.
- Strategy changes require reproducible tests and out-of-sample evidence.
