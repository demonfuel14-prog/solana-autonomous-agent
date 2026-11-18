from __future__ import annotations

import argparse
import json
import time

from .config import Settings
from .dashboard import DashboardServer
from .engine import TradingEngine
from .journal import Journal
from .market_data import DexScreenerClient
from .paper import PaperBroker
from .quotes import GeckoTerminalVerifier, JupiterQuoteClient


def main() -> None:
    parser = argparse.ArgumentParser(description="Autonomous Solana paper-trading agent")
    parser.add_argument("--once", action="store_true", help="run one market scan")
    parser.add_argument("--interval", type=int, default=None,
                        help="override scan interval (minimum 5 seconds)")
    parser.add_argument("--dashboard", action="store_true",
                        help="run the read-only local dashboard alongside the paper trader")
    args = parser.parse_args()
    settings = Settings()
    interval = args.interval or settings.scan_interval_seconds
    if interval < 5:
        parser.error("interval must be at least 5 seconds")

    market = DexScreenerClient(max_workers=settings.discovery_workers,
                               max_tokens=settings.max_discovery_tokens)
    journal = Journal(settings.database_path)
    quote_client = JupiterQuoteClient(api_key=settings.jupiter_api_key)
    verifier = GeckoTerminalVerifier() if settings.enable_gecko_verification else None
    dashboard = DashboardServer(settings.database_path, settings.dashboard_host,
                                settings.dashboard_port) if args.dashboard else None
    engine = TradingEngine(settings, market, PaperBroker(settings), journal,
                           quote_client=quote_client, verifier=verifier)
    try:
        if dashboard is not None:
            dashboard.start()
            print(json.dumps({"dashboard": f"http://{settings.dashboard_host}:{settings.dashboard_port}"}),
                  flush=True)
        while True:
            try:
                print(json.dumps(engine.scan_once(), indent=2), flush=True)
            except Exception as exc:
                print(json.dumps({"scan_error": type(exc).__name__, "message": str(exc)}), flush=True)
            if args.once:
                break
            time.sleep(interval)
    except KeyboardInterrupt:
        print("Stopped safely.")
    finally:
        if dashboard is not None:
            dashboard.close()
        market.close()
        quote_client.close()
        if verifier is not None:
            verifier.close()
        journal.close()
