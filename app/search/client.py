"""Elasticsearch connection and index management.

The instance is the one the other ELEC projects already share: we only add an index. Its name
comes from ELASTICSEARCH_INDEX, one per environment, so that a local reindex never touches
production.

The index configuration is read from two files, by the convention of the other projects:
``elasticsearch/_global.conf.json`` for the analysers (accent folding, elision, stemming) and
``elasticsearch/architectes.conf.json`` for the mapping. The second keeps that name whatever the
index: it describes the shape of the documents, not the environment.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Optional

from elasticsearch import Elasticsearch

from config import get_settings

MAPPING_FILE = "architectes.conf.json"
GLOBAL_SETTINGS_FILE = "_global.conf.json"


# ---------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------
# get_settings() builds the configuration and prints the environment banner, so it is read once
# per process. reset_settings() clears the cache, which the tests need to enable search after
# loading test.env.

@lru_cache(maxsize=1)
def _settings():
    return get_settings()


def reset_settings() -> None:
    """Forgets the cached configuration and client (tests, change of environment)."""
    _settings.cache_clear()
    _client.cache_clear()


class SearchUnavailable(RuntimeError):
    """Search is unavailable: no URL configured, instance unreachable, or index missing."""


def search_enabled() -> bool:
    """True when an instance URL is configured.

    An empty ELASTICSEARCH_URL disables search without stopping the rest of the API: that is the
    setting of the test suite.
    """
    return bool(_settings().elasticsearch_url)


def index_name() -> str:
    return _settings().elasticsearch_index


def default_page_size() -> int:
    return _settings().search_result_per_page


# ---------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------

@lru_cache(maxsize=4)
def _client(url: str, timeout: int) -> Elasticsearch:
    return Elasticsearch(url, request_timeout=timeout, max_retries=2, retry_on_timeout=True)


def get_client(timeout: int = 10) -> Elasticsearch:
    """Elasticsearch client, cached per URL.

    Raises SearchUnavailable when no URL is configured; the caller then decides whether that is
    an error (command line) or a 503 (API).
    """
    url = _settings().elasticsearch_url
    if not url:
        raise SearchUnavailable(
            "No Elasticsearch instance configured: set ELASTICSEARCH_URL in the .env file "
            "of this environment."
        )
    return _client(url, timeout)


def ping() -> bool:
    """True when the instance answers. Does not raise when it is unreachable."""
    if not search_enabled():
        return False
    try:
        return bool(get_client(timeout=3).ping())
    except Exception:
        return False


def index_exists() -> bool:
    try:
        return bool(get_client(timeout=3).indices.exists(index=index_name()))
    except SearchUnavailable:
        return False


# ---------------------------------------------------------------------
# Index configuration
# ---------------------------------------------------------------------

def _read_conf(filename: str) -> dict:
    path: Path = _settings().elasticsearch_config_path / filename
    if not path.exists():
        raise SearchUnavailable(f"Index configuration file not found: {path}")
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def load_index_conf() -> dict:
    """Body of the create request: the directory mapping plus the shared analysers."""
    payload = _read_conf(MAPPING_FILE)
    payload["settings"] = _read_conf(GLOBAL_SETTINGS_FILE)
    return payload


def delete_index(name: Optional[str] = None) -> bool:
    """Deletes the index if it exists. Returns True when it was deleted."""
    client = get_client()
    name = name or index_name()
    if not client.indices.exists(index=name):
        return False
    client.indices.delete(index=name)
    return True


def create_index(name: Optional[str] = None, rebuild: bool = False) -> str:
    """Creates the index with its analysers and mapping.

    With rebuild, the existing index is deleted first: that is the only way to change the
    analysers, which cannot be altered on a live index.
    """
    client = get_client()
    name = name or index_name()
    if rebuild:
        delete_index(name)
    elif client.indices.exists(index=name):
        return name
    client.indices.create(index=name, **load_index_conf())
    return name
