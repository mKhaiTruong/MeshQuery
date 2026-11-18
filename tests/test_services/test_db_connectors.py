import pytest

from src.services.db_connectors import (
    ConnectorRegistry,
    ReadOnlyQueryError,
    UnsupportedDomainError,
    _select_statement,
)


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO car_sales VALUES ('x', NOW(), 'HN', 'COMPLETED', 1)",
        "UPDATE car_sales SET net_amount = 0",
        "DELETE FROM car_sales",
        "DROP TABLE car_sales",
        "SELECT 1; SELECT 2",
    ],
)
def test_connector_rejects_writes_and_multiple_statements(sql):
    with pytest.raises(ReadOnlyQueryError):
        _select_statement(sql)


def test_connector_accepts_one_select_with_optional_trailing_semicolon():
    assert _select_statement(" SELECT 1; ") == "SELECT 1"


def test_connector_rejects_unknown_domain_before_connecting():
    with ConnectorRegistry() as connectors:
        with pytest.raises(UnsupportedDomainError):
            connectors.engine("unknown")
