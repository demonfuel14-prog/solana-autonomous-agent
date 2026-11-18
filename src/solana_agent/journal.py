from __future__ import annotations
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from .models import MarketPair, Signal, TradeRecord
from .quotes import QuotePreview

class Journal:
    """SQLite event journal, market feature store, and atomic broker-state checkpoint."""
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
        CREATE TABLE IF NOT EXISTS account_snapshots(
            id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, cash TEXT NOT NULL,
            equity TEXT, realized_pnl TEXT NOT NULL, daily_realized_pnl TEXT NOT NULL,
            open_positions INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS provider_health(
            provider TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_decisions_mint ON decisions(mint);
        CREATE INDEX IF NOT EXISTS idx_trades_mint_time ON trades(mint,timestamp);
        CREATE INDEX IF NOT EXISTS idx_observations_mint_time ON market_observations(mint,observed_at);
        CREATE INDEX IF NOT EXISTS idx_quotes_mint_time ON quote_observations(mint,observed_at);
        CREATE INDEX IF NOT EXISTS idx_snapshots_time ON account_snapshots(created_at);
        """)
        self.db.commit()

    def record_decision(self, signal: Signal) -> None:
        with self.db:
            self.db.execute("INSERT INTO decisions(mint,symbol,score,action,reasons) VALUES(?,?,?,?,?)",
                            (signal.mint, signal.symbol, signal.score, signal.action.value,
                             " | ".join(signal.reasons)))

    def record_trade(self, trade: TradeRecord) -> None:
        with self.db:
            self._insert_trade(trade)

    def _insert_trade(self, trade: TradeRecord) -> None:
        self.db.execute(
            "INSERT INTO trades(mint,symbol,side,quantity,price,fee,reason,timestamp) VALUES(?,?,?,?,?,?,?,?)",
            (trade.mint, trade.symbol, trade.side.value, str(trade.quantity), str(trade.price),
             str(trade.fee), trade.reason, trade.timestamp.isoformat()),
        )

    def _write_state(self, state: dict[str, Any], updated_at: str) -> None:
        payload = json.dumps(state, sort_keys=True, separators=(",", ":"))
        self.db.execute(
            "INSERT INTO account_state(id,version,payload,updated_at) VALUES(1,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET version=excluded.version, payload=excluded.payload, "
            "updated_at=excluded.updated_at",
            (self.STATE_VERSION, payload, updated_at),
        )

    def save_account_state(self, state: dict[str, Any]) -> None:
        with self.db:
            self._write_state(state, datetime.now(timezone.utc).isoformat())

    def load_account_state(self) -> dict[str, Any] | None:
        row = self.db.execute("SELECT version,payload FROM account_state WHERE id=1").fetchone()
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
        now = datetime.now(timezone.utc).isoformat()
        with self.db:
            self._insert_trade(trade)
            self._write_state(state, now)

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
        rows = [(pair.base_mint, pair.pair_address, str(pair.price_usd), str(pair.liquidity_usd),
                 pair.data_source, pair.observed_at.isoformat(), pair.model_dump_json())
                for pair in pairs]
        with self.db:
            self.db.executemany(
                "INSERT INTO market_observations(mint,pair_address,price_usd,liquidity_usd,"
                "source,observed_at,payload) VALUES(?,?,?,?,?,?,?)", rows)

    def record_account_snapshot(self, state: dict[str, Any]) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO account_snapshots(created_at,cash,equity,realized_pnl,"
                "daily_realized_pnl,open_positions) VALUES(?,?,?,?,?,?)",
                (datetime.now(timezone.utc).isoformat(), str(state["cash"]),
                 str(state["equity"]) if state.get("equity") is not None else None,
                 str(state["realized_pnl"]), str(state["daily_realized_pnl"]),
                 len(state.get("positions", []))),
            )

    def record_provider_health(self, snapshots: dict[str, dict[str, Any]]) -> None:
        updated_at = datetime.now(timezone.utc).isoformat()
        rows = [(name, json.dumps(snapshot, sort_keys=True, separators=(",", ":")),
                 updated_at) for name, snapshot in snapshots.items()]
        with self.db:
            self.db.executemany(
                "INSERT INTO provider_health(provider,payload,updated_at) VALUES(?,?,?) "
                "ON CONFLICT(provider) DO UPDATE SET payload=excluded.payload, "
                "updated_at=excluded.updated_at",
                rows,
            )

    def observation_history(self, limit: int = 100000) -> list[dict[str, Any]]:
        if not 1 <= limit <= 500000:
            raise ValueError("history limit must be between 1 and 500000")
        rows = self.db.execute(
            "SELECT payload FROM market_observations ORDER BY observed_at ASC,id ASC LIMIT ?",
            (limit,)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def dashboard_snapshot(self) -> dict[str, Any]:
        state = self.load_account_state()
        if state is not None:
            marked_at = state.get("equity_marked_at")
            try:
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(marked_at)).total_seconds()
                if age < -5 or age > 90:
                    state["equity"] = None
            except (TypeError, ValueError):
                state["equity"] = None
        trades = self.db.execute(
            "SELECT mint,symbol,side,quantity,price,fee,reason,timestamp FROM trades ORDER BY id DESC LIMIT 100"
        ).fetchall()
        decisions = self.db.execute(
            "SELECT mint,symbol,score,action,reasons,created_at FROM decisions ORDER BY id DESC LIMIT 100"
        ).fetchall()
        observation = self.db.execute(
            "SELECT COUNT(*),MAX(observed_at),COUNT(DISTINCT mint) FROM market_observations"
        ).fetchone()
        snapshots = self.db.execute(
            "SELECT created_at,cash,equity,realized_pnl,daily_realized_pnl,open_positions "
            "FROM account_snapshots ORDER BY id DESC LIMIT 200"
        ).fetchall()
        quote_count = self.db.execute("SELECT COUNT(*) FROM quote_observations").fetchone()[0]
        provider_rows = self.db.execute(
            "SELECT provider,payload,updated_at FROM provider_health ORDER BY provider"
        ).fetchall()
        return {
            "mode": "paper", "account_state": state,
            "recent_trades": [
                {"mint": r[0], "symbol": r[1], "side": r[2], "quantity": r[3],
                 "price": r[4], "fee": r[5], "reason": r[6], "timestamp": r[7]} for r in trades],
            "recent_decisions": [
                {"mint": r[0], "symbol": r[1], "score": r[2], "action": r[3],
                 "reasons": r[4], "created_at": r[5]} for r in decisions],
            "market_data": {
                "observations": observation[0] if observation else 0,
                "last_observation_at": observation[1] if observation else None,
                "unique_mints": observation[2] if observation else 0, "quotes": quote_count},
            "provider_health": [
                {"provider": row[0], **json.loads(row[1]), "updated_at": row[2]}
                for row in provider_rows
            ],
            "equity_history": [
                {"created_at": r[0], "cash": r[1], "equity": r[2],
                 "realized_pnl": r[3], "daily_realized_pnl": r[4],
                 "open_positions": r[5]} for r in reversed(snapshots)],
        }

    def close(self) -> None:
        self.db.close()
