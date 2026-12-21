"""Verify connectivity to the application's PostgreSQL database.

Intended for operational validation: run inside the web container or on a
host that can reach the database. Exits non-zero on failure.
"""

import os
import sys

import psycopg


def main() -> int:
    password = os.environ.get("POSTGRES_PASSWORD")
    if not password:
        print("error: POSTGRES_PASSWORD is not set", file=sys.stderr)
        return 2

    conninfo = psycopg.conninfo.make_conninfo(
        host=os.environ.get("POSTGRES_HOST", "db"),
        port=os.environ.get("POSTGRES_PORT", "5432"),
        dbname=os.environ.get("POSTGRES_DB", "app_db"),
        user=os.environ.get("POSTGRES_USER", "app_user"),
        password=password,
        connect_timeout=5,
    )
    with psycopg.connect(conninfo) as conn, conn.cursor() as cur:
        cur.execute("SELECT version()")
        (version,) = cur.fetchone()
    print(f"connected: {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
