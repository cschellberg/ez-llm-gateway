"""Database connectivity test - uses the DATABASE_URL configured in env/.env."""
from ez_llm_gateway.db import check_connection, create_database


def test_database_connectivity():
    create_database()
    assert check_connection() is True
