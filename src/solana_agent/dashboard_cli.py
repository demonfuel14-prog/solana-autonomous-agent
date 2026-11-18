from __future__ import annotations

import argparse
from pathlib import Path

from .config import Settings
from .dashboard import DashboardServer


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the read-only local paper-trading dashboard")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args()
    settings = Settings()
    host = args.host or settings.dashboard_host
    port = args.port or settings.dashboard_port
    if host not in ("127.0.0.1", "localhost", "::1"):
        parser.error("dashboard binds to loopback only; public exposure is not supported")
    server = DashboardServer(settings.database_path, host, port)
    try:
        server.start()
        print(f"Dashboard: http://{host}:{port} (read-only; Ctrl+C to stop)", flush=True)
        import threading
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        server.close()
