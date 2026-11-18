from datetime import datetime, timezone
from decimal import Decimal
from solana_agent.journal import Journal
from solana_agent.models import DecisionAction, Signal, Side, TradeRecord

def test_journal_persists_decisions_and_trades(tmp_path):
    j = Journal(tmp_path / "state.sqlite3")
    j.record_decision(Signal(mint="mint", symbol="T", score=80, action=DecisionAction.BUY, reasons=("test",)))
    j.record_trade(TradeRecord(mint="mint", symbol="T", side=Side.BUY, quantity=Decimal("1"),
        price=Decimal("2"), fee=Decimal("0.01"), reason="test", timestamp=datetime.now(timezone.utc)))
    assert j.db.execute("select count(*) from decisions").fetchone()[0] == 1
    assert j.db.execute("select count(*) from trades").fetchone()[0] == 1
    j.close()


def test_journal_persists_provider_health_snapshot(tmp_path):
    journal = Journal(tmp_path / "health.sqlite3")
    journal.record_provider_health({
        "jupiter": {"requests": 4, "successes": 3, "failures": 1, "circuit_state": "closed"}
    })
    snapshot = journal.dashboard_snapshot()
    assert snapshot["provider_health"][0]["provider"] == "jupiter"
    assert snapshot["provider_health"][0]["requests"] == 4
    journal.close()
