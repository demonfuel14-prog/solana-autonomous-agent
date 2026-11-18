from datetime import datetime, timezone
import httpx
import pytest
from solana_agent.market_data import DexScreenerClient

class FakeClient:
    def __init__(self, responses): self.responses = list(responses); self.urls = []
    def get(self, url):
        self.urls.append(url)
        item = self.responses.pop(0)
        return httpx.Response(item[0], json=item[1], request=httpx.Request("GET", url))

def test_dexscreener_normalizes_solana_pair():
    profiles = [{"chainId":"solana", "tokenAddress":"mint-abc"}, {"chainId":"ethereum", "tokenAddress":"ignored"}]
    details = [{"chainId":"solana", "pairAddress":"pair-abc", "baseToken":{"address":"mint-abc","symbol":"ABC"},
        "priceUsd":"0.25", "liquidity":{"usd":120000}, "volume":{"m5":1000,"h1":5000,"h24":300000},
        "txns":{"m5":{"buys":30,"sells":10}}, "priceChange":{"m5":4,"h1":12},
        "marketCap":1000000,"fdv":1200000,"pairCreatedAt":int(datetime(2026,1,1,tzinfo=timezone.utc).timestamp()*1000)}]
    fake = FakeClient([(200, profiles), (200, details)])
    pairs = DexScreenerClient(client=fake).trending_solana_pairs(limit=10)
    assert len(pairs) == 1 and pairs[0].base_mint == "mint-abc"
    assert pairs[0].price_usd == 0.25 and pairs[0].buys_5m == 30 and len(fake.urls) == 2

def test_dexscreener_rejects_invalid_limit():
    with pytest.raises(ValueError): DexScreenerClient(client=FakeClient([])).trending_solana_pairs(0)

def test_dexscreener_handles_non_list_profiles():
    with pytest.raises(ValueError):
        DexScreenerClient(client=FakeClient([(200, {"unexpected": True})])).trending_solana_pairs()

def test_dexscreener_skips_http_failure_for_pair_detail():
    client = DexScreenerClient(client=FakeClient([(200, [{"chainId":"solana","tokenAddress":"m"}]), (429, {})]))
    assert client.trending_solana_pairs() == []
