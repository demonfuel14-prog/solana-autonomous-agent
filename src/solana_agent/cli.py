import argparse
import json
import time
from .config import Settings
from .engine import TradingEngine
from .journal import Journal
from .market_data import DexScreenerClient
from .paper import PaperBroker

def main() -> None:
    parser = argparse.ArgumentParser(description="Autonomous Solana paper-trading agent")
    parser.add_argument("--once", action="store_true", help="run one market scan")
    parser.add_argument("--interval", type=int, default=None, help="override scan interval (minimum 5 seconds)")
    args = parser.parse_args()
    settings = Settings()
    interval = args.interval or settings.scan_interval_seconds
    if interval < 5: parser.error("interval must be at least 5 seconds")
    market = DexScreenerClient(); journal = Journal(settings.database_path)
    engine = TradingEngine(settings, market, PaperBroker(settings), journal)
    try:
        while True:
            try: print(json.dumps(engine.scan_once(), indent=2), flush=True)
            except Exception as exc: print(json.dumps({"scan_error": type(exc).__name__, "message": str(exc)}), flush=True)
            if args.once: break
            time.sleep(interval)
    except KeyboardInterrupt: print("Stopped safely.")
    finally: market.close(); journal.close()
