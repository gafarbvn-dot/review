"""Local PostgreSQL for development machines without Docker.

Starts (or reuses) an embedded PostgreSQL via `pgserver`, creates the `gbo_ip`
database, applies all migrations and prints a GBO_DATABASE_URL to export.
Listens on a Unix socket only, so it is not reachable from the network.

    uv run python scripts/dev_db.py            # start + migrate, print URL
    uv run python scripts/dev_db.py --stop     # stop the server

The data directory defaults to $TMPDIR/gbo-ip-dev-pg (override with --pgdata).
It must be a path without spaces.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

import pgserver
import psycopg
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url

REPO_ROOT = Path(__file__).resolve().parents[1]
DB_NAME = "gbo_ip"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pgdata", default=str(Path(tempfile.gettempdir()) / "gbo-ip-dev-pg"))
    parser.add_argument("--stop", action="store_true")
    args = parser.parse_args()
    if " " in args.pgdata:
        print("--pgdata must not contain spaces (PostgreSQL socket path).", file=sys.stderr)
        return 2
    Path(args.pgdata).mkdir(parents=True, exist_ok=True)

    server = pgserver.get_server(args.pgdata, cleanup_mode=None)
    if args.stop:
        server.cleanup_mode = "stop"
        server.cleanup()
        print("Stopped.")
        return 0

    base = make_url(server.get_uri())
    with psycopg.connect(
        base.set(drivername="postgresql").render_as_string(hide_password=False), autocommit=True
    ) as conn:
        if (
            conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,)).fetchone()
            is None
        ):
            conn.execute(f'CREATE DATABASE "{DB_NAME}"')  # type: ignore[arg-type]

    url = base.set(drivername="postgresql+psycopg", database=DB_NAME).render_as_string(
        hide_password=False
    )
    config = Config(str(REPO_ROOT / "apps" / "api" / "alembic.ini"))
    config.attributes["database_url"] = url
    os.environ.setdefault("GBO_ENV", "development")
    command.upgrade(config, "head")
    print(url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
