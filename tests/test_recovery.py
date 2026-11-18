import sqlite3
from decimal import Decimal
import pytest
from solana_agent.config import Settings
from solana_agent.journal import Journal
from solana_agent.paper import PaperBroker

def test_broker_state_restores_positions_and_accounting(tmp_path):
    path = tmp_path / "agent.sqlite3"
    settings = Settings(database_path=path, fee_rate=Decimal("0"), slippage_rate=Decimal("0"))
    journal = Journal(path)
    broker = PaperBroker(settings)
    trade = broker.buy("mint-a", "AAA", Decimal("1"), Decimal("5"), "test")
    journal.record_trade_and_state(trade, broker.export_state())
    expected_cash = broker.cash
    journal.close()
    restarted_journal = Journal(path)
    restarted = PaperBroker(settings)
    state = restarted_journal.load_account_state()
    assert state is not None
    restarted.restore_state(state)
    assert restarted.cash == expected_cash
    assert "mint-a" in restarted.positions
    assert restarted.positions["mint-a"].quantity == broker.positions["mint-a"].quantity
    restarted_journal.close()

def test_trade_and_state_update_roll_back_together(tmp_path):
    path = tmp_path / "atomic.sqlite3"
    journal = Journal(path)
    broker = PaperBroker(Settings(database_path=path))
    journal.save_account_state(broker.export_state())
    broker.buy("mint-a", "AAA", Decimal("1"), Decimal("5"), "test")
    trade = broker.trades[-1]
    journal.db.execute("CREATE TRIGGER reject_account_update BEFORE UPDATE ON account_state "
                       "BEGIN SELECT RAISE(ABORT, 'injected checkpoint failure'); END;")
    journal.db.commit()
    with pytest.raises(sqlite3.IntegrityError):
        journal.record_trade_and_state(trade, broker.export_state())
    assert journal.db.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == 0
    journal.close()

def test_corrupt_account_state_fails_closed(tmp_path):
    journal = Journal(tmp_path / "corrupt.sqlite3")
    journal.db.execute("INSERT INTO account_state(id,version,payload,updated_at) "
                       "VALUES(1,1,'not-json','now')")
    journal.db.commit()
    with pytest.raises(RuntimeError):
        journal.load_account_state()
    journal.close()
