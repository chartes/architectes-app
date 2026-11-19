"""Full-text search, on the Elasticsearch instance shared by the ELEC projects.

Three modules: ``client`` holds the connection and creates the index from the files in
``elasticsearch/``; ``indexer`` builds the documents from the database and sends them in bulk;
``query`` holds the search query and the formatting of results.

The database stays the single source of truth: the index is rebuilt in full by
``manage.py --config <env> es-index`` and carries nothing that does not come from it.
"""

from app.search.client import (  # noqa: F401
    SearchUnavailable,
    create_index,
    default_page_size,
    delete_index,
    get_client,
    index_exists,
    index_name,
    ping,
    reset_settings,
    search_enabled,
)
