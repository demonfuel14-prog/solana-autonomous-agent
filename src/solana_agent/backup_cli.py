from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from .backup import create_backup, inspect_database, restore_backup
from .config import Settings


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create, verify, or restore a SQLite paper-trading backup"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="create a consistent SQLite backup")
    create.add_argument("--output", type=Path, default=None)
    verify = commands.add_parser("verify", help="verify backup integrity and agent schema")
    verify.add_argument("path", type=Path)
    restore = commands.add_parser("restore", help="restore a backup to the configured database")
    restore.add_argument("path", type=Path)
    restore.add_argument("--replace", action="store_true",
                         help="replace the configured database file if it exists")
    restore.add_argument("--confirm-agent-stopped", action="store_true",
                         help="confirm the trader and every process using SQLite are stopped")
    args = parser.parse_args()
    settings = Settings()

    if args.command == "create":
        output = args.output or Path("backups") / (
            "agent-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + ".sqlite3"
        )
        result = create_backup(settings.database_path, output)
    elif args.command == "verify":
        result = inspect_database(args.path)
    else:
        if not args.confirm_agent_stopped:
            parser.error("stop the agent, then pass --confirm-agent-stopped before restoring")
        result = restore_backup(args.path, settings.database_path, replace=args.replace)
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    main()
