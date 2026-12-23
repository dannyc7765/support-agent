"""Database access. AccountReader is the only database object the agent is given."""
import json

import psycopg
from psycopg import conninfo, sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import Settings


class ToolTimeout(Exception):
    pass


class ToolFailure(Exception):
    pass


def create_reader_role(conn: psycopg.Connection, name: str, password: str) -> None:
    """Create the read-only login unless it exists.

    Roles belong to the whole server but advisory locks only to one database, so a set-up in another
    database can create the role first. That is fine: the role is then there, with its settings.
    """
    if conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,)).fetchone():
        return
    try:
        with conn.transaction():
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(name), password))
            conn.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(sql.Identifier(name)))
    except (psycopg.errors.UniqueViolation, psycopg.errors.DuplicateObject):
        pass


def init_db(settings: Settings, seed_tickets: bool = True) -> None:
    schema = (settings.data_dir.parent / "backend/app/schema.sql").read_text(encoding="utf-8")
    data = json.loads((settings.data_dir / "accounts.json").read_text(encoding="utf-8"))
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(7301)")  # one set-up at a time in this database
        create_reader_role(conn, "agent_ro", settings.agent_db_password)
        conn.execute(schema)
        with conn.cursor() as cur:
            for table, rows in (("accounts", data["accounts"]), ("invoices", data["invoices"])):
                for row in rows:
                    cur.execute(sql.SQL("INSERT INTO {} ({}) VALUES ({}) ON CONFLICT DO NOTHING").format(
                        sql.Identifier(table), sql.SQL(",").join(map(sql.Identifier, row)),
                        sql.SQL(",").join(sql.Placeholder() * len(row))), list(row.values()))
            empty = cur.execute("SELECT NOT EXISTS (SELECT 1 FROM tickets)").fetchone()[0]
            if seed_tickets and empty:
                # Demo tickets come from the development split, never from the test split.
                lines = (settings.data_dir / "tickets/dev.jsonl").read_text(encoding="utf-8").splitlines()
                for t in [json.loads(x) for x in lines][::8]:
                    cur.execute("INSERT INTO tickets (account_id, subject, body) VALUES (%s, %s, %s)",
                                (t["account_id"], t["subject"], t["body"]))


def make_pool(settings: Settings) -> ConnectionPool:
    return ConnectionPool(settings.database_url, min_size=1, max_size=8, open=True,
                          kwargs={"row_factory": dict_row})


class AccountReader:
    """Read-only lookups through the restricted agent_ro login.

    The queries are fixed. The model can choose a lookup by name, never the SQL or the account.
    """

    QUERIES = {
        "overview": "SELECT id, company, owner_name, plan, billing_cycle, seats, status, renews_on, trial_ends_on,"
                    " trial_extended, ended_on, cancel_at_period_end, storage_used_gb, storage_limit_gb, region"
                    " FROM accounts",
        "invoices": "SELECT number, issued_on, amount_usd, status FROM invoices ORDER BY issued_on DESC LIMIT 12",
    }

    def __init__(self, settings: Settings):
        url = conninfo.make_conninfo(settings.database_url, user="agent_ro", password=settings.agent_db_password)
        self.timeout_ms = settings.sql_timeout_ms
        self.pool = ConnectionPool(url, min_size=1, max_size=8, open=True, kwargs={"row_factory": dict_row})

    def lookup(self, account_id: str, names: list[str]) -> dict:
        try:
            with self.pool.connection(timeout=self.timeout_ms / 1000) as conn:
                conn.execute("SELECT set_config('app.account_id', %s, true), set_config('statement_timeout', %s, true)",
                             (account_id, str(self.timeout_ms)))
                rows = {n: conn.execute(self.QUERIES[n]).fetchall() for n in names}
        except psycopg.errors.QueryCanceled as e:
            raise ToolTimeout("account lookup timed out") from e
        except Exception as e:
            raise ToolFailure(f"account lookup failed: {type(e).__name__}") from e
        return json.loads(json.dumps(rows, default=str))

    def close(self) -> None:
        self.pool.close()
