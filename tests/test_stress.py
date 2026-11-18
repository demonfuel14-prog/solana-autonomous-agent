from decimal import Decimal
import random
import pytest
from solana_agent.config import Settings
from solana_agent.models import MarketPair
from solana_agent.paper import PaperBroker

@pytest.mark.parametrize("case", range(1500))
def test_parameterized_price_validation_stress(case):
    with pytest.raises(ValueError):
        MarketPair(chain_id="solana", pair_address=f"pair-{case}",
                   base_mint=f"mint-{case}", price_usd=Decimal("-1"))

def test_ten_thousand_zero_cost_paper_round_trips():
    settings = Settings(starting_balance=Decimal("100"), fee_rate=Decimal("0"),
                        slippage_rate=Decimal("0"), max_position_pct=Decimal("0.25"),
                        max_open_positions=1)
    broker = PaperBroker(settings)
    for index in range(10000):
        mint = f"stress-{index}"
        broker.buy(mint, "T", Decimal("1"), Decimal("1"), "deterministic stress")
        broker.sell(mint, Decimal("1"), "deterministic stress close")
        assert broker.cash == Decimal("100")
        assert not broker.positions
    assert broker.realized_pnl == Decimal("0")
    assert len(broker.trades) == 20000

def test_two_thousand_random_costed_round_trips_preserve_ledger_invariants():
    rng = random.Random(20261118)
    settings = Settings(starting_balance=Decimal("1000000"),
                        fee_rate=Decimal("0.006"), slippage_rate=Decimal("0.01"),
                        max_position_pct=Decimal("0.01"), max_open_positions=1)
    broker = PaperBroker(settings)
    for index in range(2000):
        mint = f"random-{index}"
        entry = Decimal(str(rng.uniform(0.00001, 1000))).quantize(Decimal("0.00000001"))
        move = Decimal(str(rng.uniform(0.75, 1.35))).quantize(Decimal("0.000001"))
        broker.buy(mint, "RND", entry, Decimal("100"), "randomized accounting stress")
        broker.sell(mint, entry * move, "randomized accounting close")
        assert not broker.positions
        assert abs(broker.cash - (settings.starting_balance + broker.realized_pnl)) < Decimal("0.0000001")
        state = broker.export_state()
        restarted = PaperBroker(settings)
        restarted.restore_state(state)
        assert restarted.cash == broker.cash
        assert restarted.realized_pnl == broker.realized_pnl
    assert len(broker.trades) == 4000
