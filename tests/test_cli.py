from solana_agent import cli

def test_cli_once_runs_one_cycle_and_closes_resources(monkeypatch, capsys, tmp_path):
    class FakeMarket:
        closed = False
        def close(self): self.closed = True
    class FakeJournal:
        closed = False
        def close(self): self.closed = True
    class FakeEngine:
        def __init__(self, *args): pass
        def scan_once(self): return {"markets_seen": 0, "entries": [], "exits": []}
    market, journal = FakeMarket(), FakeJournal()
    monkeypatch.setattr(cli, "DexScreenerClient", lambda: market)
    monkeypatch.setattr(cli, "Journal", lambda path: journal)
    monkeypatch.setattr(cli, "TradingEngine", FakeEngine)
    from solana_agent.config import Settings
    settings = Settings(database_path=tmp_path / "db.sqlite3")
    monkeypatch.setattr(cli, "Settings", lambda: settings)
    monkeypatch.setattr("sys.argv", ["solana-agent", "--once"])
    cli.main()
    assert '"markets_seen": 0' in capsys.readouterr().out
    assert market.closed and journal.closed
