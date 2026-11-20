import pytest

from src.agents.query_registry import Domain
from src.services.db_connectors import (
    ConnectorRegistry,
    ReadOnlyQueryError,
    UnsupportedDomainError,
    _select_statement,
)


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO orders VALUES ('x', NOW(), 'completed', 1, 0)",
        "UPDATE orders SET gross_amount = 0",
        "DELETE FROM orders",
        "DROP TABLE orders",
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


def test_connector_routes_both_products_to_postgres():
    from src.config import Settings

    settings = Settings(_env_file=None, marketing_db_reader_password="unused", sales_db_reader_password="unused")
    with ConnectorRegistry(settings) as connectors:
        assert connectors.engine(Domain.MARKETING).url.drivername == "postgresql+psycopg2"
        assert connectors.engine(Domain.SALES).url.drivername == "postgresql+psycopg2"
        assert connectors.engine(Domain.MARKETING).url.database == "marketing"
        assert connectors.engine(Domain.SALES).url.database == "sales"
        assert connectors.engine("marketing") is connectors.engine(Domain.MARKETING)
