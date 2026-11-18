from solana_agent import cli
from solana_agent.config import Settings

def test_cli_once_runs_one_cycle_and_closes_resources(monkeypatch, capsys, tmp_path):
    class FakeMarket:
        closed = False
        def __init__(self, **kwargs):
            self.kwargs = kwargs
        def close(self):
            self.closed = True
    class FakeJournal:
        closed = False
        def __init__(self, path):
            self.path = path
        def close(self):
            self.closed = True
    class FakeQuoteClient:
        closed = False
        def __init__(self, **kwargs):
            self.kwargs = kwargs
        def close(self):
            self.closed = True
    class FakeEngine:
        def __init__(self, *args, **kwargs):
            pass
        def scan_once(self):
            return {"markets_seen": 0, "entries": [], "exits": [], "mode": "paper"}

    market_holder = {}
    journal_holder = {}
    quote_holder = {}
    def make_market(**kwargs):
        market_holder["value"] = FakeMarket(**kwargs)
        return market_holder["value"]
    def make_journal(path):
        journal_holder["value"] = FakeJournal(path)
        return journal_holder["value"]
    def make_quote(**kwargs):
        quote_holder["value"] = FakeQuoteClient(**kwargs)
        return quote_holder["value"]

    monkeypatch.setattr(cli, "DexScreenerClient", make_market)
    monkeypatch.setattr(cli, "Journal", make_journal)
    monkeypatch.setattr(cli, "JupiterQuoteClient", make_quote)
    monkeypatch.setattr(cli, "GeckoTerminalVerifier", lambda: None)
    monkeypatch.setattr(cli, "TradingEngine", FakeEngine)
    settings = Settings(database_path=tmp_path / "db.sqlite3")
    monkeypatch.setattr(cli, "Settings", lambda: settings)
    monkeypatch.setattr("sys.argv", ["solana-agent", "--once"])
    cli.main()
    assert '"markets_seen": 0' in capsys.readouterr().out
    assert market_holder["value"].closed
    assert journal_holder["value"].closed
    assert quote_holder["value"].closed
