import socket
from datetime import datetime, timezone
from decimal import Decimal

import httpx
import pytest

from solana_agent.config import Settings
from solana_agent.dashboard import DashboardServer
from solana_agent.journal import Journal
from solana_agent.paper import PaperBroker


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_dashboard_serves_read_only_status_and_rejects_unknown_route(tmp_path):
    path = tmp_path / "dash.sqlite3"
    journal = Journal(path)
    broker = PaperBroker(Settings(database_path=path))
    state = broker.export_state()
    state["equity"] = "100"
    state["equity_marked_at"] = datetime.now(timezone.utc).isoformat()
    journal.save_account_state(state)
    journal.record_provider_health({"dexscreener": {
        "requests": 2, "attempts": 3, "successes": 2, "failures": 0,
        "retries": 1, "average_latency_ms": 12.5, "circuit_state": "closed",
    }})
    journal.close()

    server = DashboardServer(path, port=free_port())
    server.start()
    try:
        base = f"http://127.0.0.1:{server.server.server_address[1]}"
        with httpx.Client() as client:
            page = client.get(base + "/")
            assert page.status_code == 200
            assert "Solana Autonomous Agent" in page.text
            api = client.get(base + "/api/state")
            assert api.status_code == 200
            payload = api.json()
            assert payload["mode"] == "paper"
            assert Decimal(payload["account_state"]["cash"]) == Decimal("100")
            assert Decimal(payload["account_state"]["equity"]) == Decimal("100")
            assert Decimal(payload["account_state"]["starting_balance"]) == Decimal("100")
            assert "Total P&amp;L" in page.text
            assert payload["provider_health"][0]["provider"] == "dexscreener"
            assert payload["provider_health"][0]["retries"] == 1
            assert client.get(base + "/bad").status_code == 404
    finally:
        server.close()


def test_dashboard_cannot_bind_to_public_interface(tmp_path):
    with pytest.raises(ValueError):
        DashboardServer(tmp_path / "db.sqlite3", host="0.0.0.0")
