from datetime import datetime, timezone
import httpx
import pytest

from solana_agent.market_data import DexScreenerClient, MarketDataUnavailable


class FakeClient:
    def __init__(self, primary=None, pair_payload=None):
        self.primary = primary if primary is not None else []
        self.pair_payload = pair_payload if pair_payload is not None else []
        self.urls = []

    def get(self, url, **kwargs):
        self.urls.append((url, kwargs))
        if url.endswith("/token-profiles/latest/v1"):
            payload = self.primary
        elif url.endswith("/tokens/v1/solana/mint-abc"):
            payload = self.pair_payload
        elif "/latest/dex/search" in url:
            payload = {"pairs": []}
        else:
            payload = []
        return httpx.Response(200, json=payload, request=httpx.Request("GET", url))


def test_dexscreener_merges_feeds_and_normalizes_solana_pair():
    profiles = [{"chainId": "solana", "tokenAddress": "mint-abc"},
                {"chainId": "ethereum", "tokenAddress": "ignored"}]
    pair = {
        "chainId": "solana", "pairAddress": "pair-abc",
        "baseToken": {"address": "mint-abc", "symbol": "ABC"},
        "quoteToken": {"address": "usdc", "symbol": "USDC"},
        "priceUsd": "0.25", "liquidity": {"usd": 120000},
        "volume": {"m5": 1000, "h1": 5000, "h24": 300000},
        "txns": {"m5": {"buys": 30, "sells": 10}},
        "priceChange": {"m5": 4, "h1": 12}, "marketCap": 1000000, "fdv": 1200000,
        "pairCreatedAt": int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp() * 1000),
    }
    client = FakeClient(profiles, [pair])
    pairs = DexScreenerClient(client=client).trending_solana_pairs(limit=10)
    assert len(pairs) == 1 and pairs[0].base_mint == "mint-abc"
    assert pairs[0].price_usd == 0.25 and pairs[0].buys_5m == 30
    assert pairs[0].data_source == "dexscreener"
    assert any("/token-boosts/latest/v1" in url for url, _ in client.urls)
    assert any("/latest/dex/search" in url for url, _ in client.urls)


def test_dexscreener_rejects_invalid_limit():
    with pytest.raises(ValueError):
        DexScreenerClient(client=FakeClient()).trending_solana_pairs(0)


def test_dexscreener_rejects_malformed_primary_profiles():
    with pytest.raises(ValueError):
        DexScreenerClient(client=FakeClient({"unexpected": True})).trending_solana_pairs()


def test_dexscreener_skips_non_solana_search_pairs():
    client = FakeClient(primary=[])
    original_get = client.get

    def get(url, **kwargs):
        if "/latest/dex/search" in url:
            payload = {"pairs": [{"chainId": "ethereum", "pairAddress": "eth",
                                  "baseToken": {"address": "mint"}}]}
            return httpx.Response(200, json=payload, request=httpx.Request("GET", url))
        return original_get(url, **kwargs)

    client.get = get
    assert DexScreenerClient(client=client).trending_solana_pairs() == []


def test_discovery_continues_when_primary_feed_is_down():
    profiles = [{"chainId": "solana", "tokenAddress": "mint-abc"}]
    pair = {
        "chainId": "solana", "pairAddress": "pair-abc",
        "baseToken": {"address": "mint-abc", "symbol": "ABC"},
        "quoteToken": {"address": "usdc", "symbol": "USDC"},
        "priceUsd": "1", "liquidity": {"usd": 120000},
        "volume": {"m5": 1000, "h1": 5000, "h24": 300000},
        "txns": {"m5": {"buys": 30, "sells": 10}},
        "priceChange": {"m5": 4, "h1": 12},
    }

    class DegradedClient:
        def __init__(self):
            self.calls = []
        def get(self, url, **kwargs):
            self.calls.append(url)
            if url.endswith("/token-profiles/latest/v1"):
                return httpx.Response(503, json={}, request=httpx.Request("GET", url))
            if url.endswith("/token-boosts/latest/v1"):
                return httpx.Response(200, json=profiles, request=httpx.Request("GET", url))
            if url.endswith("/tokens/v1/solana/mint-abc"):
                return httpx.Response(200, json=[pair], request=httpx.Request("GET", url))
            if "/latest/dex/search" in url:
                return httpx.Response(200, json={"pairs": []}, request=httpx.Request("GET", url))
            return httpx.Response(200, json=[], request=httpx.Request("GET", url))

    client = DegradedClient()
    pairs = DexScreenerClient(client=client).trending_solana_pairs()
    assert len(pairs) == 1 and pairs[0].base_mint == "mint-abc"
    assert any(url.endswith("/token-boosts/latest/v1") for url in client.calls)


def test_all_discovery_feeds_fail_closed():
    class DownClient:
        def get(self, url, **kwargs):
            return httpx.Response(503, json={}, request=httpx.Request("GET", url))

    with pytest.raises((MarketDataUnavailable, httpx.HTTPStatusError)):
        DexScreenerClient(client=DownClient()).trending_solana_pairs()



def test_malformed_nested_pair_fields_are_skipped_not_crashed():
    malformed = [
        {"chainId": "solana", "baseToken": "not-an-object"},
        {"chainId": "solana", "baseToken": {}, "quoteToken": {}, "txns": "bad"},
        {
            "chainId": "solana",
            "baseToken": {},
            "quoteToken": {},
            "txns": {"m5": "bad"},
        },
        {
            "chainId": "solana",
            "baseToken": {},
            "quoteToken": {},
            "txns": {"m5": {"buys": float("inf"), "sells": 0}},
        },
    ]
    client = FakeClient(
        primary=[{"chainId": "solana", "tokenAddress": "mint-abc"}],
        pair_payload=malformed,
    )
    assert DexScreenerClient(client=client).trending_solana_pairs() == []
