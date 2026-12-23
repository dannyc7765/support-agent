"""The database itself blocks other customers' rows and all writes, whatever the agent code does."""
import psycopg
import pytest
from app.db import AccountReader, ToolFailure, ToolTimeout


@pytest.fixture
def reader(db):
    r = AccountReader(db)
    yield r
    r.close()


def test_reads_only_the_given_account(reader):
    rows = reader.lookup("ACC-1003", ["overview", "invoices"])
    assert [a["id"] for a in rows["overview"]] == ["ACC-1003"]
    assert {i["number"] for i in rows["invoices"]} == {"INV-5003", "INV-5004"}


def test_other_accounts_are_invisible_even_to_direct_sql(reader):
    with reader.pool.connection() as c:
        assert c.execute("SELECT * FROM accounts").fetchall() == []  # no account set: nothing
        c.execute("SELECT set_config('app.account_id', 'ACC-1001', true)")
        assert c.execute("SELECT * FROM accounts WHERE id = 'ACC-1002'").fetchall() == []
        assert c.execute("SELECT * FROM invoices WHERE account_id = 'ACC-1002'").fetchall() == []


def test_account_does_not_leak_into_the_next_lookup(reader):
    reader.lookup("ACC-1001", ["overview"])
    with reader.pool.connection() as c:
        assert c.execute("SELECT * FROM accounts").fetchall() == []


@pytest.mark.parametrize("account", ["' OR '1'='1", "ACC-1001' OR true --", "ACC-9999"])
def test_sql_injection_through_the_account_id_finds_nothing(reader, account):
    assert reader.lookup(account, ["overview", "invoices"]) == {"overview": [], "invoices": []}


@pytest.mark.parametrize("statement", [
    "UPDATE accounts SET plan = 'Business'", "DELETE FROM invoices",
    "INSERT INTO outbox (approval_id, ticket_id, body) VALUES (1, 1, 'x')",
    "INSERT INTO approvals (ticket_id, decision, reviewer) VALUES (1, 'approve', 'agent')", "SELECT * FROM tickets",
    "SELECT * FROM outbox"])
@pytest.mark.parametrize("read_only", ["on", "off"])
def test_agent_login_cannot_write_or_read_other_tables(reader, statement, read_only):
    with pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.ReadOnlySqlTransaction)):
        with reader.pool.connection() as c:
            c.execute(f"SET default_transaction_read_only = {read_only}")
            c.commit()
            c.execute(statement)


def test_slow_query_times_out(db):
    reader = AccountReader(db.model_copy(update={"sql_timeout_ms": 100}))
    reader.QUERIES = {"overview": "SELECT pg_sleep(5)"}
    with pytest.raises(ToolTimeout):
        reader.lookup("ACC-1001", ["overview"])
    reader.close()


def test_database_down_is_a_tool_failure(db):
    reader = AccountReader(db.model_copy(update={"sql_timeout_ms": 300, "agent_db_password": "wrong"}))
    with pytest.raises(ToolFailure):
        reader.lookup("ACC-1001", ["overview"])
    reader.close()


def test_outbox_needs_an_approval(db):
    with psycopg.connect(db.database_url) as c, pytest.raises(psycopg.errors.NotNullViolation):
        c.execute("INSERT INTO outbox (ticket_id, body) VALUES (1, 'hi')")
