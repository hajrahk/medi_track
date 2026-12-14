"""SQL Server connectivity (pyodbc). Credentials are read from configuration only."""
from contextlib import contextmanager

import pyodbc

from config import Config


def build_connection_string(database=None):
    """Build an ODBC connection string. `database` overrides the configured DB (e.g. 'master')."""
    parts = [
        f"DRIVER={{{Config.DB_DRIVER}}}",
        f"SERVER={Config.DB_SERVER}",
        f"DATABASE={database or Config.DB_NAME}",
        f"TrustServerCertificate={Config.DB_TRUST_SERVER_CERTIFICATE}",
    ]
    if Config.DB_TRUSTED_CONNECTION:
        parts.append("Trusted_Connection=yes")
    else:
        parts.append(f"UID={Config.DB_USER}")
        parts.append(f"PWD={Config.DB_PASSWORD}")
    return ";".join(parts) + ";"


def get_connection(database=None, autocommit=False):
    """Open a new connection. Caller is responsible for closing it."""
    return pyodbc.connect(build_connection_string(database), autocommit=autocommit, timeout=30)


@contextmanager
def db_cursor(commit=True):
    """Yield a cursor inside a transaction: commit on success, rollback on any error."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        yield cur
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def fetch_all(sql, params=()):
    """Run a SELECT and return a list of dicts."""
    with db_cursor(commit=False) as cur:
        cur.execute(sql, params)
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


def fetch_one(sql, params=()):
    rows = fetch_all(sql, params)
    return rows[0] if rows else None


def check_connection():
    """Return (ok, message) describing database reachability."""
    try:
        row = fetch_one("SELECT DB_NAME() AS db, @@VERSION AS version")
        return True, f"Connected to {row['db']}"
    except Exception as exc:  # pragma: no cover - environment dependent
        return False, str(exc)
