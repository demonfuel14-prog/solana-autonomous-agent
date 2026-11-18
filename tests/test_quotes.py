from decimal import Decimal
import httpx
import pytest
from solana_agent.quotes import GeckoTerminalVerifier, JupiterQuoteClient, QuoteUnavailable, prices_agree

class QuoteClient:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []
    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return httpx.Response(200, json=self.payload, request=httpx.Request("GET", url))

def test_jupiter_v2_quote_preview_is_read_only_and_normalized():
    client = QuoteClient({"inAmount":"5000000","outAmount":"123456","priceImpact":{"percent":0.8},
                          "routePlan":[{"swapInfo":{"label":"Raydium"}}],"transaction":None})
    quote = JupiterQuoteClient(client=client, sleeper=lambda _: None).preview_buy(
        "token-mint", Decimal("5"))
    assert quote.input_amount == 5_000_000
    assert quote.output_amount == 123_456
    assert quote.price_impact_pct == Decimal("0.8")
    assert quote.route_labels == ("Raydium",)
    params = client.calls[0][1]["params"]
    assert "taker" not in params and "outputMint" in params

def test_jupiter_rejects_high_price_impact_and_missing_impact():
    high = QuoteClient({"inAmount":"1000000","outAmount":"200","priceImpact":{"percent":4},
                        "transaction":None})
    with pytest.raises(QuoteUnavailable):
        JupiterQuoteClient(client=high, sleeper=lambda _: None).preview_buy(
            "mint", Decimal("1"), Decimal("3"))
    missing = QuoteClient({"inAmount":"1000000","outAmount":"200","transaction":None})
    with pytest.raises(QuoteUnavailable):
        JupiterQuoteClient(client=missing, sleeper=lambda _: None).preview_buy("mint", Decimal("1"))

def test_jupiter_converts_legacy_price_impact_ratio():
    client = QuoteClient({"inAmount":"1000000","outAmount":"200","priceImpactPct":"0.008",
                          "transaction":None})
    quote = JupiterQuoteClient(client=client, sleeper=lambda _: None).preview_buy(
        "mint", Decimal("1"))
    assert quote.price_impact_pct == Decimal("0.800")

def test_geckoterminal_uses_deepest_matching_pool_for_secondary_price():
    payload = {"data":[
        {"attributes":{"base_token_price_usd":"0.9","reserve_in_usd":"1000"},
         "relationships":{"base_token":{"data":{"id":"solana_mint"}},
                          "quote_token":{"data":{"id":"solana_usdc"}}}},
        {"attributes":{"base_token_price_usd":"1.01","reserve_in_usd":"10000"},
         "relationships":{"base_token":{"data":{"id":"solana_mint"}},
                          "quote_token":{"data":{"id":"solana_usdc"}}}},
    ]}
    verifier = GeckoTerminalVerifier(client=QuoteClient(payload), sleeper=lambda _: None)
    assert verifier.price_usd("mint") == Decimal("1.01")

def test_price_agreement_rejects_invalid_and_out_of_band_quotes():
    assert prices_agree(Decimal("1"), Decimal("1.05"), Decimal("8"))
    assert not prices_agree(Decimal("1"), Decimal("1.2"), Decimal("8"))
    assert not prices_agree(Decimal("0"), Decimal("1"), Decimal("8"))


def test_jupiter_requires_null_transaction_and_matching_input_amount():
    missing_transaction = QuoteClient({
        "inAmount": "1000000", "outAmount": "200", "priceImpact": 0.2,
    })
    with pytest.raises(QuoteUnavailable, match="quote-only"):
        JupiterQuoteClient(
            client=missing_transaction, sleeper=lambda _: None
        ).preview_buy("mint", Decimal("1"))

    wrong_amount = QuoteClient({
        "inAmount": "900000", "outAmount": "200",
        "priceImpact": 0.2, "transaction": None,
    })
    with pytest.raises(QuoteUnavailable, match="input amount"):
        JupiterQuoteClient(
            client=wrong_amount, sleeper=lambda _: None
        ).preview_buy("mint", Decimal("1"))
