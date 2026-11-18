from datetime import datetime, timedelta, timezone
from decimal import Decimal
from solana_agent.config import Settings
from solana_agent.engine import TradingEngine
from solana_agent.journal import Journal
from solana_agent.models import MarketPair
from solana_agent.paper import PaperBroker

class MarketStub:
    def __init__(self, pairs): self.pairs = pairs
    def trending_solana_pairs(self): return self.pairs

def candidate(mint="mint-a", price="1"):
    now = datetime.now(timezone.utc)
    return MarketPair(chain_id="solana", pair_address="pair-"+mint, base_mint=mint, base_symbol="AAA",
        price_usd=Decimal(price), liquidity_usd=Decimal("150000"), volume_24h_usd=Decimal("500000"),
        buys_5m=100, sells_5m=20, price_change_5m_pct=Decimal("5"), price_change_1h_pct=Decimal("15"),
        pair_created_at=now-timedelta(hours=3), observed_at=now)

def test_engine_opens_only_paper_position_and_journals(tmp_path):
    settings = Settings(database_path=tmp_path/"db.sqlite3")
    journal = Journal(settings.database_path); broker = PaperBroker(settings)
    engine = TradingEngine(settings, MarketStub([candidate()]), broker, journal)
    result = engine.scan_once()
    assert result["markets_seen"] == 1 and result["entries"] == ["mint-a"]
    assert "mint-a" in broker.positions
    assert journal.db.execute("select count(*) from decisions").fetchone()[0] == 1
    assert journal.db.execute("select count(*) from trades").fetchone()[0] == 1
    journal.close()

def test_engine_sells_when_take_profit_is_reached(tmp_path):
    settings = Settings(database_path=tmp_path/"db.sqlite3")
    journal = Journal(settings.database_path); broker = PaperBroker(settings)
    broker.buy("mint-a", "AAA", Decimal("1"), Decimal("5"), "seed position")
    engine = TradingEngine(settings, MarketStub([candidate(price="2")]), broker, journal)
    result = engine.scan_once()
    assert result["exits"] == ["mint-a"] and "mint-a" not in broker.positions
    journal.close()

def test_engine_does_not_reenter_same_token_immediately_after_exit(tmp_path):
    settings = Settings(database_path=tmp_path/"db.sqlite3")
    journal = Journal(settings.database_path); broker = PaperBroker(settings)
    broker.buy("mint-a", "AAA", Decimal("1"), Decimal("5"), "seed position")
    engine = TradingEngine(settings, MarketStub([candidate(price="2")]), broker, journal)
    result = engine.scan_once()
    assert result["exits"] == ["mint-a"] and result["entries"] == [] and broker.positions == {}
    journal.close()
