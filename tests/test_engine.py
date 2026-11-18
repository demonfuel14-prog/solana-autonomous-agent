from datetime import datetime, timedelta, timezone
from decimal import Decimal

from solana_agent.config import Settings
from solana_agent.engine import TradingEngine
from solana_agent.journal import Journal
from solana_agent.models import MarketPair
from solana_agent.paper import PaperBroker
from solana_agent.quotes import QuotePreview


class MarketStub:
    def __init__(self, pairs):
        self.pairs = pairs
    def trending_solana_pairs(self, limit=100):
        return self.pairs


class JupiterStub:
    def preview_buy(self, mint, amount, max_impact):
        return QuotePreview("usdc", mint, int(amount * 1000000), 12345,
                            Decimal("0.25"), ("TestDEX",), datetime.now(timezone.utc))


def candidate(mint="mint-a", price="1", observed_at=None):
    now = datetime.now(timezone.utc)
    return MarketPair(
        chain_id="solana", pair_address="pair-" + mint, base_mint=mint, base_symbol="AAA",
        price_usd=Decimal(price), liquidity_usd=Decimal("150000"),
        volume_24h_usd=Decimal("500000"), buys_5m=100, sells_5m=20,
        price_change_5m_pct=Decimal("5"), price_change_1h_pct=Decimal("15"),
        pair_created_at=now - timedelta(hours=3), observed_at=observed_at or now,
    )


def test_engine_opens_only_verified_paper_position_and_journals(tmp_path):
    settings = Settings(database_path=tmp_path / "db.sqlite3", enable_gecko_verification=False)
    journal = Journal(settings.database_path)
    broker = PaperBroker(settings)
    engine = TradingEngine(settings, MarketStub([candidate()]), broker, journal,
                           quote_client=JupiterStub())
    result = engine.scan_once()
    assert result["mode"] == "paper" and result["markets_seen"] == 1
    assert result["entries"] == ["mint-a"] and "mint-a" in broker.positions
    assert journal.db.execute("select count(*) from decisions").fetchone()[0] == 1
    assert journal.db.execute("select count(*) from trades").fetchone()[0] == 1
    assert journal.db.execute("select count(*) from quote_observations").fetchone()[0] == 1
    assert result["equity_status"] == "fresh"
    journal.close()


def test_engine_sells_when_take_profit_is_reached(tmp_path):
    settings = Settings(database_path=tmp_path / "db.sqlite3", enable_gecko_verification=False)
    journal = Journal(settings.database_path)
    broker = PaperBroker(settings)
    broker.buy("mint-a", "AAA", Decimal("1"), Decimal("5"), "seed position")
    engine = TradingEngine(settings, MarketStub([candidate(price="2")]), broker, journal,
                           quote_client=JupiterStub())
    result = engine.scan_once()
    assert result["exits"] == ["mint-a"] and "mint-a" not in broker.positions
    journal.close()


def test_engine_never_exits_a_position_using_stale_market_data(tmp_path):
    settings = Settings(database_path=tmp_path / "db.sqlite3", enable_gecko_verification=False)
    journal = Journal(settings.database_path)
    broker = PaperBroker(settings)
    broker.buy("mint-a", "AAA", Decimal("1"), Decimal("5"), "seed position")
    stale = candidate(price="2", observed_at=datetime.now(timezone.utc) - timedelta(minutes=10))
    engine = TradingEngine(settings, MarketStub([stale]), broker, journal,
                           quote_client=JupiterStub())
    result = engine.scan_once()
    assert result["exits"] == [] and result["stale_positions"] == ["mint-a"]
    assert "mint-a" in broker.positions and result["equity"] is None
    journal.close()
