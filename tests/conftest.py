"""
Pytest configuration.

The tests only read data: they run against the local database
(db/architectes.local.sqlite) unless DATABASE_URI is set in the environment.
"""

import os

import pytest

from config import load_environment

# The database engine is created from the settings when the app is imported,
# so the environment must be ready before any import of the app.
os.environ.setdefault("DATABASE_URI", "db/architectes.local.sqlite")
# the variables already set above are not overridden by test.env
load_environment("test")

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return create_app(env_name="test")


@pytest.fixture(scope="session")
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def api(client, app):
    """GET helper prefixing the path with the API prefix of the settings."""
    prefix = app.state.settings.app_url_prefix or "/api"

    def get(path, **params):
        return client.get(f"{prefix}{path}", params=params)

    return get
