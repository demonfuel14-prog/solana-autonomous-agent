from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import MarketPair, Signal, TradeRecord
from .quotes import QuotePreview


class Journal:
    """SQLite event journal and atomic broker-state checkpoint."""

    STATE_VERSION = 1

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.db = sqlite3.connect(path, timeout=30)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA busy_timeout=30000")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS decisions(
            id INTEGER PRIMARY KEY, mint TEXT NOT NULL, symbol TEXT NOT NULL,
            score INTEGER NOT NULL, action TEXT NOT NULL, reasons TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS trades(
            id INTEGER PRIMARY KEY, mint TEXT NOT NULL, symbol TEXT NOT NULL,
            side TEXT NOT NULL, quantity TEXT NOT NULL, price TEXT NOT NULL,
            fee TEXT NOT NULL, reason TEXT NOT NULL, timestamp TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS account_state(
            id INTEGER PRIMARY KEY CHECK(id = 1), version INTEGER NOT NULL,
            payload TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS market_observations(
            id INTEGER PRIMARY KEY, mint TEXT NOT NULL, pair_address TEXT NOT NULL,
            price_usd TEXT NOT NULL, liquidity_usd TEXT NOT NULL,
            score INTEGER, source TEXT NOT NULL, observed_at TEXT NOT NULL,
            payload TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS quote_observations(
            id INTEGER PRIMARY KEY, mint TEXT NOT NULL, provider TEXT NOT NULL,
            input_amount TEXT NOT NULL, output_amount TEXT NOT NULL,
            price_impact_pct TEXT NOT NULL, route_labels TEXT NOT NULL,
            observed_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_decisions_mint ON decisions(mint);
        CREATE INDEX IF NOT EXISTS idx_trades_mint_time ON trades(mint,timestamp);
        CREATE INDEX IF NOT EXISTS idx_observations_mint_time
            ON market_observations(mint,observed_at);
        CREATE INDEX IF NOT EXISTS idx_quotes_mint_time
            ON quote_observations(mint,observed_at);
        """)
        self.db.commit()

    def record_decision(self, signal: Signal) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO decisions(mint,symbol,score,action,reasons) VALUES(?,?,?,?,?)",
                (signal.mint, signal.symbol, signal.score, signal.action.value,
                 " | ".join(signal.reasons)),
            )

    def record_trade(self, trade: TradeRecord) -> None:
        with self.db:
            self._insert_trade(trade)

    def _insert_trade(self, trade: TradeRecord) -> None:
        self.db.execute(
            "INSERT INTO trades(mint,symbol,side,quantity,price,fee,reason,timestamp) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (trade.mint, trade.symbol, trade.side.value, str(trade.quantity),
             str(trade.price), str(trade.fee), trade.reason, trade.timestamp.isoformat()),
        )

    def save_account_state(self, state: dict[str, Any]) -> None:
        payload = json.dumps(state, sort_keys=True, separators=(",", ":"))
        now = datetime.now(timezone.utc).isoformat()
        with self.db:
            self.db.execute(
                "INSERT INTO account_state(id,version,payload,updated_at) VALUES(1,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET version=excluded.version, "
                "payload=excluded.payload, updated_at=excluded.updated_at",
                (self.STATE_VERSION, payload, now),
            )

    def load_account_state(self) -> dict[str, Any] | None:
        row = self.db.execute(
            "SELECT version,payload FROM account_state WHERE id=1"
        ).fetchone()
        if row is None:
            return None
        version, payload = row
        if version != self.STATE_VERSION:
            raise RuntimeError(f"unsupported persisted account-state version: {version}")
        try:
            value = json.loads(payload)
        except (TypeError, json.JSONDecodeError) as exc:
            raise RuntimeError("persisted account state is corrupt; refusing to reset account") from exc
        if not isinstance(value, dict):
            raise RuntimeError("persisted account state has an invalid root; refusing to reset account")
        return value

    def record_trade_and_state(self, trade: TradeRecord, state: dict[str, Any]) -> None:
        payload = json.dumps(state, sort_keys=True, separators=(",", ":"))
        now = datetime.now(timezone.utc).isoformat()
        with self.db:
            self._insert_trade(trade)
            self.db.execute(
                "INSERT INTO account_state(id,version,payload,updated_at) VALUES(1,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET version=excluded.version, "
                "payload=excluded.payload, updated_at=excluded.updated_at",
                (self.STATE_VERSION, payload, now),
            )

    def record_quote(self, mint: str, quote: QuotePreview) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO quote_observations(mint,provider,input_amount,output_amount,"
                "price_impact_pct,route_labels,observed_at) VALUES(?,?,?,?,?,?,?)",
                (mint, quote.provider, str(quote.input_amount), str(quote.output_amount),
                 str(quote.price_impact_pct), " | ".join(quote.route_labels),
                 quote.received_at.isoformat()),
            )

    def record_observations(self, pairs: list[MarketPair]) -> None:
        rows = [
            (pair.base_mint, pair.pair_address, str(pair.price_usd),
             str(pair.liquidity_usd), pair.data_source, pair.observed_at.isoformat(),
             pair.model_dump_json())
            for pair in pairs
        ]
        with self.db:
            self.db.executemany(
                "INSERT INTO market_observations(mint,pair_address,price_usd,liquidity_usd,"
                "source,observed_at,payload) VALUES(?,?,?,?,?,?,?)", rows
            )

    def observation_history(self, limit: int = 100000) -> list[dict[str, Any]]:
        if not 1 <= limit <= 500000:
            raise ValueError("history limit must be between 1 and 500000")
        rows = self.db.execute(
            "SELECT payload FROM market_observations ORDER BY observed_at ASC,id ASC LIMIT ?",
            (limit,),
        ).fetchall()
        return [json.loads(row[0]) for row in rows]

    def dashboard_snapshot(self) -> dict[str, Any]:
        state = self.load_account_state()
        trades = self.db.execute(
            "SELECT mint,symbol,side,quantity,price,fee,reason,timestamp "
            "FROM trades ORDER BY id DESC LIMIT 100"
        ).fetchall()
        decisions = self.db.execute(
            "SELECT mint,symbol,score,action,reasons,created_at "
            "FROM decisions ORDER BY id DESC LIMIT 100"
        ).fetchall()
        observation = self.db.execute(
            "SELECT COUNT(*),MAX(observed_at),COUNT(DISTINCT mint) FROM market_observations"
        ).fetchone()
        quote_count = self.db.execute("SELECT COUNT(*) FROM quote_observations").fetchone()[0]
        return {
            "mode": "paper",
            "account_state": state,
            "recent_trades": [
                {"mint": r[0], "symbol": r[1], "side": r[2], "quantity": r[3],
                 "price": r[4], "fee": r[5], "reason": r[6], "timestamp": r[7]}
                for r in trades
            ],
            "recent_decisions": [
                {"mint": r[0], "symbol": r[1], "score": r[2], "action": r[3],
                 "reasons": r[4], "created_at": r[5]}
                for r in decisions
            ],
            "market_data": {
                "observations": observation[0] if observation else 0,
                "last_observation_at": observation[1] if observation else None,
                "unique_mints": observation[2] if observation else 0,
                "quotes": quote_count,
            },
        }

    def close(self) -> None:
        self.db.close()
