"""Offline tests for the local DB audit's safety and verdict boundaries."""

import json
from copy import deepcopy

import psycopg2
import pytest

from scripts import check_db_reader_permissions as audit
from src.config import Settings


def snapshot():
    identity = {
        "current_user": "marketing_reader",
        "session_user": "marketing_reader",
        "database": "marketing",
        "server_version": "16",
        "transaction_read_only": "off",
        "database_temp": True,
        "database_create": False,
        "schema_create": False,
        "schema_usage": True,
        "can_assume_database_owner": False,
        "can_assume_schema_owner": False,
    }
    roles = [
        {
            "rolname": "marketing_reader",
            **{
                name: False
                for name in (
                    "rolsuper",
                    "rolcreatedb",
                    "rolcreaterole",
                    "rolreplication",
                    "rolbypassrls",
                    "database_create",
                    "schema_create",
                )
            },
        }
    ]
    tables = [
        {
            "table_name": name,
            "owner": "marketing_loader",
            "can_assume_owner": False,
            "assumable_write_roles": [],
            "select": True,
            "first_column": "campaign_id",
            **{privilege: False for privilege in audit.WRITE_PRIVILEGES},
        }
        for name in ("campaigns", "ad_spend")
    ]
    return identity, roles, tables


class SimulatedDBError(psycopg2.Error):
    def __init__(self, state):
        super().__init__("do not publish database exception text")
        self.state = state

    @property
    def pgcode(self):
        return self.state


class FakeCursor:
    def __init__(self, identity, roles, tables, state="42501"):
        self.identity, self.roles, self.tables, self.state = identity, roles, tables, state
        self.calls = []
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def execute(self, statement):
        self.calls.append(statement)
        if any(word in repr(statement) for word in ("INSERT INTO", "UPDATE ", "DELETE FROM")) and self.state:
            raise SimulatedDBError(self.state)

    def fetchone(self):
        return deepcopy(self.identity)

    def fetchall(self):
        return deepcopy(self.roles if self.calls[-1] == audit.ROLE_SQL else self.tables)


class FakeConnection:
    def __init__(self, *args, **kwargs):
        self.reader = FakeCursor(*args, **kwargs)
        self.rolled_back = False
        self.closed = False

    def cursor(self, **kwargs):
        return self.reader

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True

    def commit(self):
        pytest.fail("Audit must never commit")


def settings():
    return Settings(_env_file=None, marketing_db_reader_password="unit")


def test_remote_endpoint_is_rejected_before_connection():
    config = settings().model_copy(update={"marketing_db_host": "example.invalid"})

    def unexpected(**kwargs):
        pytest.fail("Must not connect to a non-loopback DB")

    with pytest.raises(ValueError, match="loopback"):
        audit.audit_domain(config, "marketing", connect=unexpected)


def test_db_permission_denials_are_measured_with_readonly_transaction_disabled():
    connection = FakeConnection(*snapshot())
    params = []

    def connect(**kwargs):
        params.append(kwargs)
        return connection

    result = audit.audit_domain(settings(), "marketing", probe_writes=True, connect=connect)
    assert result["status"] == "PASS"
    assert "default_transaction_read_only=off" in params[0]["options"]
    assert params[0]["user"] == result["identity"]["current_user"]
    probes = [probe for table in result["tables"] for probe in table["write_probes"]]
    assert len(probes) == 6 and all(probe["status"] == "DENIED" and probe["sqlstate"] == "42501" for probe in probes)
    assert connection.rolled_back and connection.closed
    assert "password" not in json.dumps(result)
    assert sum(statement == "ROLLBACK TO SAVEPOINT permission_probe" for statement in connection.reader.calls) == 6


@pytest.mark.parametrize("state", ["25006", "23502", "42601"])
def test_transaction_or_syntax_errors_do_not_prove_role_is_readonly(state):
    connection = FakeConnection(*snapshot(), state=state)
    result = audit.audit_domain(settings(), "marketing", probe_writes=True, connect=lambda **kwargs: connection)
    assert result["status"] == "INCONCLUSIVE"
    assert all(probe["status"] == "INCONCLUSIVE" for table in result["tables"] for probe in table["write_probes"])
    assert connection.rolled_back and connection.closed


def test_unexpected_write_permission_is_reported_and_zero_row_statements_rolled_back():
    connection = FakeConnection(*snapshot(), state=None)
    result = audit.audit_domain(settings(), "marketing", probe_writes=True, connect=lambda **kwargs: connection)
    assert result["status"] == "FINDINGS"
    assert {"code": "unexpected_write_allowed"} in result["findings"]
    statements = [
        repr(statement)
        for statement in connection.reader.calls
        if any(word in repr(statement) for word in ("INSERT INTO", "UPDATE ", "DELETE FROM"))
    ]
    assert len(statements) == 6 and all("WHERE FALSE" in statement for statement in statements)
    assert all("DROP TABLE" not in repr(statement) for statement in connection.reader.calls)
    assert connection.rolled_back and connection.closed


@pytest.mark.parametrize(
    "problem", ["superuser", "owner", "write", "missing_table", "missing_select", "assumable_writer", "schema_create"]
)
def test_acl_findings_are_not_hidden_and_overprivileged_writes_are_not_exercised(problem):
    identity, roles, tables = snapshot()
    if problem == "superuser":
        roles[0]["rolsuper"] = True
    elif problem == "owner":
        tables[0]["can_assume_owner"] = True
    elif problem == "write":
        tables[0]["update"] = True
    elif problem == "missing_table":
        tables.pop()
    elif problem == "missing_select":
        tables[0]["select"] = False
    elif problem == "assumable_writer":
        tables[0]["assumable_write_roles"] = ["writer"]
    else:
        roles[0]["schema_create"] = True
    connection = FakeConnection(identity, roles, tables)
    result = audit.audit_domain(settings(), "marketing", probe_writes=True, connect=lambda **kwargs: connection)
    assert result["status"] == "FINDINGS"
    assert result["findings"]
    assert not any(table["write_probes"] for table in result["tables"])
    assert connection.rolled_back and connection.closed


def test_readonly_session_setting_does_not_substitute_for_acl_probe():
    identity, roles, tables = snapshot()
    identity["transaction_read_only"] = "on"
    connection = FakeConnection(identity, roles, tables)
    result = audit.audit_domain(settings(), "marketing", probe_writes=True, connect=lambda **kwargs: connection)
    assert result["status"] == "INCONCLUSIVE"
    assert not any(table["write_probes"] for table in result["tables"])


def test_connection_exception_never_serializes_password_or_error_text():
    def connect(**kwargs):
        raise psycopg2.OperationalError("sensitive connection and password data")

    result = audit.audit_domain(settings(), "marketing", connect=connect)
    assert result["status"] == "ERROR"
    assert result["error"] == {"type": "OperationalError", "sqlstate": None}
    assert "password" not in json.dumps(result)


def test_failed_rollback_closes_connection_and_prevents_pass():
    connection = FakeConnection(*snapshot())

    def failed():
        raise SimulatedDBError("08006")

    connection.rollback = failed
    result = audit.audit_domain(settings(), "marketing", connect=lambda **kwargs: connection)
    assert result["status"] == "ERROR"
    assert connection.closed
    assert "do not publish" not in json.dumps(result)


def test_cli_refuses_overwrite_before_reading_config(monkeypatch, tmp_path):
    output = tmp_path / "existing.json"
    output.write_text("keep", encoding="utf-8")
    monkeypatch.setattr(audit, "Settings", lambda: pytest.fail("Must not read config"))
    with pytest.raises(SystemExit) as error:
        audit.main(["--output", str(output)])
    assert error.value.code == 2
    assert output.read_text() == "keep"
