import sqlite3
from pathlib import Path
from .models import Signal, TradeRecord

class Journal:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS decisions(id INTEGER PRIMARY KEY, mint TEXT NOT NULL, symbol TEXT NOT NULL, score INTEGER NOT NULL, action TEXT NOT NULL, reasons TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY, mint TEXT NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL, quantity TEXT NOT NULL, price TEXT NOT NULL, fee TEXT NOT NULL, reason TEXT NOT NULL, timestamp TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_decisions_mint ON decisions(mint);
        CREATE INDEX IF NOT EXISTS idx_trades_mint_time ON trades(mint,timestamp);
        """)
        self.db.commit()

    def record_decision(self, signal: Signal) -> None:
        self.db.execute("INSERT INTO decisions(mint,symbol,score,action,reasons) VALUES(?,?,?,?,?)",
                        (signal.mint, signal.symbol, signal.score, signal.action.value, " | ".join(signal.reasons)))
        self.db.commit()

    def record_trade(self, trade: TradeRecord) -> None:
        self.db.execute("INSERT INTO trades(mint,symbol,side,quantity,price,fee,reason,timestamp) VALUES(?,?,?,?,?,?,?,?)",
                        (trade.mint, trade.symbol, trade.side.value, str(trade.quantity), str(trade.price),
                         str(trade.fee), trade.reason, trade.timestamp.isoformat()))
        self.db.commit()

    def close(self) -> None: self.db.close()
