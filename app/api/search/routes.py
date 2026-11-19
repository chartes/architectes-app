"""Full-text search endpoint.

Search is the only service of the API that depends on a third party (Elasticsearch), so it
degrades cleanly: when the instance is not configured, is unreachable, or the index has not been
built yet, /search answers 503 with the reason and the rest of the API keeps serving.
"""

from typing import Dict, List, Optional

from elasticsearch import ApiError, NotFoundError
from elasticsearch import ConnectionError as ESConnectionError
from fastapi import HTTPException, Query

from app.api.routes import router
from app.api.schemas import SearchOut, SearchStatusOut
from app.search import SearchUnavailable, index_exists, index_name, ping, search_enabled
from app.search.client import default_page_size
from app.search.query import ENTITY_TYPES, SORTS, search


def _unavailable(detail: str) -> HTTPException:
    return HTTPException(status_code=503, detail=detail)


@router.get("/search", response_model=SearchOut, tags=["Search"])
def api_search(
    q: Optional[str] = Query(None, min_length=2, description=(
        "Search terms. Accepts a quoted phrase, +required, -excluded, trailing* truncation. "
        "When absent, every notice answers and the endpoint serves as a browsable index."
    )),
    page: int = Query(1, ge=1, description="Page number"),
    size: Optional[int] = Query(None, ge=1, le=200, description="Page size"),
    type: Optional[List[str]] = Query(None, description=(
        "Kinds of notice to keep: " + ", ".join(ENTITY_TYPES) + ". Repeatable."
    )),
    name: Optional[str] = Query(None, description=(
        "Filter on the name, as a substring and accent-insensitive: \"ron\" keeps FERRON. "
        "A table filter: it restricts without weighing on the ranking."
    )),
    town_like: Optional[str] = Query(None, description=(
        "Filter on the town, by word prefix: \"ferrand\" keeps Clermont-Ferrand. Distinct from "
        "`town`, which asks for the exact value of a facet."
    )),
    town: Optional[str] = Query(None, description="Exact town (value of a facet)"),
    building_type: Optional[str] = Query(None, description="Exact building type (value of a facet)"),
    architect_id: Optional[int] = Query(None, description="Notices attached to this architect"),
    letter: Optional[str] = Query(None, min_length=1, max_length=1,
                                  description="Initial of the name (accent insensitive)"),
    sort: Optional[str] = Query(None, description=(
        "Sort: " + ", ".join(SORTS) + ". Relevance by default when q is given, alphabetical "
        "order otherwise."
    )),
    order: Optional[str] = Query(None, description="Sort direction: asc or desc"),
    highlight: bool = Query(True, description="Return the highlighted fragments"),
    facets: bool = Query(True, description="Return the facet counts"),
):
    """Searches the text of the notices, the names, the towns and the building types.

    The response has the page shape of the indexes (items, total, page, size, pages) plus the
    facets, whose two scopes differ:

    - `facets.entity_type` ignores the `type` parameter: it says how many notices of each kind
      would answer, which feeds the pivots to the other indexes;
    - `facets.initial` counts the initials of the kind asked for, ignoring the chosen initial, so
      the letter bar keeps all its letters once one is clicked;
    - `facets.town` and `facets.building_type` only cover the notices kept, since they filter
      them.

    `total` counts the notices kept, that is, the ones `items` paginates.
    """
    if sort is not None and sort not in SORTS:
        raise HTTPException(
            status_code=422,
            detail=f"Tri inconnu : {sort}. Attendu : {', '.join(SORTS)}",
        )
    if order is not None and order not in ("asc", "desc"):
        raise HTTPException(status_code=422, detail=f"Sens de tri inconnu : {order}. Attendu : asc ou desc")
    if type:
        inconnus = [valeur for valeur in type if valeur not in ENTITY_TYPES]
        if inconnus:
            raise HTTPException(
                status_code=422,
                detail=f"Type de notice inconnu : {', '.join(inconnus)}. Attendu : {', '.join(ENTITY_TYPES)}",
            )

    try:
        return search(
            q=q,
            page=page,
            size=size or default_page_size(),
            entity_types=type,
            town=town,
            building_type=building_type,
            architect_id=architect_id,
            letter=letter,
            sort=sort,
            order=order,
            highlight=highlight,
            facets=facets,
            name=name,
            town_like=town_like,
        )
    except SearchUnavailable as error:
        raise _unavailable(str(error)) from error
    except NotFoundError as error:
        raise _unavailable(
            f"Index '{index_name()}' does not exist yet: build it with "
            "python manage.py --config <env> es-index"
        ) from error
    except ESConnectionError as error:
        raise _unavailable(
            "Elasticsearch is unreachable: check ELASTICSEARCH_URL and that the instance runs."
        ) from error
    except ApiError as error:
        # query refused by Elasticsearch: the input is returned to the client as it stands
        raise HTTPException(status_code=400, detail=f"Search refused: {error}") from error


@router.get("/search/status", response_model=SearchStatusOut, tags=["Search"])
def api_search_status():
    """Search status: configuration, reachability of the instance, presence of the index.

    Tells why /search answers 503, and lets the front decide whether to offer full text.
    """
    configured = search_enabled()
    reachable = ping() if configured else False
    index_present = index_exists() if reachable else False
    return {
        "enabled": configured and reachable and index_present,
        "configured": configured,
        "reachable": reachable,
        "index": index_name(),
        "index_exists": index_present,
        "entity_types": list(ENTITY_TYPES),
    }
