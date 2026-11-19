"""Search query and result formatting.

The directory is about architects: the search returns their notices first, while buildings,
places and cited persons serve as facets and as pivots to the indexes. Two levels of counting
answer those two roles:

- the ``entity_type`` facet ignores the type restriction asked by the caller, so the page can
  announce "3 buildings and 3 places also match" and link to them;
- ``town`` and ``building_type`` only cover the notices kept, since they serve to filter them.

Technically the type restriction is a ``post_filter``: Elasticsearch applies it to the results
but not to the top-level aggregations, which gives exactly those two scopes.

The query itself is a ``simple_query_string``. It accepts the syntax scholars expect of a
directory — a quoted phrase, ``+`` and ``-`` to require or exclude a word, ``*`` at the end of a
word — and, unlike ``query_string``, it does not fail on malformed input.
"""

from typing import Dict, List, Optional, Sequence

from unidecode import unidecode

from app.search.client import get_client, index_name

ENTITY_TYPES = ("architect", "person", "building", "place")

# Field weights. The name comes before everything else; the stem comes after the exact form so
# as not to upset the ranking.
#
# The `architects` field — the names of the architects attached to a building, a place or a cited
# person — is deliberately absent: it is indexed for filtering, not for free search. Including it
# brought up the whole work of every namesake as soon as one searched a first name.
QUERY_FIELDS = (
    "title^6",
    "town^2.5",
    "placename^2",
    "biography^1.5",
    "bibliography^1.2",
    "building_type^1",
    "biography.stem^0.8",
    "bibliography.stem^0.6",
)

# Highlighted fields, in two groups, with the number of fragments returned for each.
#
# The body of the notice first: that is what teaches something. Failing that, what ties the
# notice to the term without being its name — the town, the building type.
#
# The name is not highlighted: it is already the first column of the table.
HIGHLIGHT_BODY = {
    "biography": 3,
    "bibliography": 2,
    "placename": 1,
}
HIGHLIGHT_IDENTITY = {
    "town": 2,
    "building_type": 2,
}
HIGHLIGHT_FIELDS = {**HIGHLIGHT_BODY, **HIGHLIGHT_IDENTITY}

# Facets covering the notices kept: these are the indexes of the original site
RESULT_FACETS = {
    "town": "town.raw",
    "building_type": "building_type.raw",
}

# Count by initial, for the letter bar. Apart from the other facets: it is not capped, and it
# must stay complete even when a letter is selected, or the bar would lose its other letters.
INITIAL_FACET = "initial"

# Weight per kind of notice. The directory is about architects: their notice must come before a
# derived entry that merely carries their name. Without this, BM25 puts a cited person whose
# document holds three words before the architect notice of several thousand characters.
ENTITY_WEIGHTS = {
    "architect": 1.6,
    "building": 1.0,
    "place": 0.9,
    "person": 0.5,
}

# Sorts offered by the API: "score" is relevance, "name" the alphabetical order of the
# directory, accent- and case-insensitive thanks to the title.sort normaliser.
SORTS = {
    "score": "_score",
    "name": "title.sort",
}


def build_query(
    q: Optional[str] = None,
    town: Optional[str] = None,
    building_type: Optional[str] = None,
    architect_id: Optional[int] = None,
    name: Optional[str] = None,
    town_like: Optional[str] = None,
) -> dict:
    """Body of the query, without the type restriction, which is applied as a post_filter.

    With no search term every notice answers: the search page is also the browsable index.
    """
    # Three ways to satisfy the search, any one will do: the terms are found in the queried
    # fields; they open a name, so that "Lass" finds Lassus; or they sit inside a name, so that
    # "ron" finds FERRON — what the SQL indexes did with LIKE %…%. The prefix clause requires
    # every term, otherwise a two-letter word would bring back half the directory.
    core = {
        "bool": {
            "should": [
                {
                    "simple_query_string": {
                        "query": q,
                        "fields": list(QUERY_FIELDS),
                        "default_operator": "and",
                        # expansion stays bounded: the corpus is small
                        "flags": "AND|OR|NOT|PHRASE|PREFIX|WHITESPACE|ESCAPE",
                        "lenient": True,
                    }
                },
                {"match": {"title.prefix": {"query": q, "operator": "and", "boost": 2}}},
                # substring inside a name; low weight, so exact and prefix matches stay ahead.
                {"match": {"title.infix": {"query": q, "operator": "and", "boost": 0.5}}},
            ],
            "minimum_should_match": 1,
        }
    }

    filters: List[dict] = []
    # Table column filters. They restrict without weighting: a filtered column answers or it
    # does not. The name is matched as a substring, the town by word prefix, so that "ferrand"
    # finds Clermont-Ferrand.
    if name:
        filters.append({"match": {"title.infix": {"query": name, "operator": "and"}}})
    if town_like:
        filters.append({"match_phrase_prefix": {"town": {"query": town_like}}})
    if town:
        filters.append({"term": {"town.raw": town}})
    if building_type:
        filters.append({"term": {"building_type.raw": building_type}})
    if architect_id is not None:
        filters.append({"term": {"architect_ids": architect_id}})

    boolean_query = {
        "bool": {
            "must": [core] if q else [],
            # boost only: a name found as such comes before an occurrence inside a text
            "should": [{"match_phrase": {"title": {"query": q, "boost": 4}}}] if q else [],
            "filter": filters,
            "minimum_should_match": 0,
        }
    }

    # the weight is multiplicative: it reorders without flattening the relevance gap
    return {
        "function_score": {
            "query": boolean_query,
            "functions": [
                {"filter": {"term": {"entity_type": entity_kind}}, "weight": weight}
                for entity_kind, weight in ENTITY_WEIGHTS.items()
            ],
            "score_mode": "first",
            "boost_mode": "multiply",
        }
    }


def build_highlight() -> dict:
    return {
        "pre_tags": ["<mark>"],
        "post_tags": ["</mark>"],
        "fragment_size": 180,
        "number_of_fragments": 3,
        # close fragments on a sentence boundary where possible
        "boundary_scanner": "sentence",
        "fields": {
            field: {"number_of_fragments": count}
            for field, count in HIGHLIGHT_FIELDS.items()
        },
    }


def _type_filter(entity_types: Optional[Sequence[str]]) -> Optional[dict]:
    return {"terms": {"entity_type": list(entity_types)}} if entity_types else None


def _letter_filter(letter: Optional[str]) -> Optional[dict]:
    # title.sort is folded to lowercase without accents: so is the letter asked for
    return {"prefix": {"title.sort": unidecode(letter).lower()}} if letter else None


def build_post_filter(
    entity_types: Optional[Sequence[str]] = None,
    letter: Optional[str] = None,
) -> Optional[dict]:
    """Restrictions applied to the results but not to the top-level aggregations."""
    clauses = [c for c in (_type_filter(entity_types), _letter_filter(letter)) if c]
    if not clauses:
        return None
    return clauses[0] if len(clauses) == 1 else {"bool": {"filter": clauses}}


def build_aggregations(
    entity_types: Optional[Sequence[str]] = None,
    letter: Optional[str] = None,
    facet_size: int = 30,
) -> dict:
    """Aggregations at three scopes; see the module header.

    Each facet must ignore the restriction it serves to set, or it would lose its other values
    at the first click.
    """
    type_clause = _type_filter(entity_types)
    letter_clause = _letter_filter(letter)

    # 1. every type, neither type nor letter applied: the pivots to the other indexes
    aggs: Dict[str, dict] = {
        "entity_type": {"terms": {"field": "entity_type", "size": len(ENTITY_TYPES)}}
    }

    # 2. the initial: filtered by type, but not by the chosen initial
    initials = {INITIAL_FACET: {"terms": {"field": "initial", "size": 40, "order": {"_key": "asc"}}}}
    if type_clause:
        aggs["initials"] = {"filter": type_clause, "aggregations": initials}
    else:
        aggs.update(initials)

    # 3. town and building type: filtered by type and letter, they describe what is shown
    kept = {
        name: {"terms": {"field": field, "size": facet_size}}
        for name, field in RESULT_FACETS.items()
    }
    clauses = [c for c in (type_clause, letter_clause) if c]
    if clauses:
        clause = clauses[0] if len(clauses) == 1 else {"bool": {"filter": clauses}}
        aggs["kept"] = {"filter": clause, "aggregations": kept}
    else:
        aggs.update(kept)

    return aggs


# ---------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------

def _format_highlight(fragments: Dict[str, List[str]]) -> Optional[str]:
    """Joins the highlighted fragments into one string, separated by an ellipsis.

    The body of the notice comes first; identity fields are only returned when it yields
    nothing.
    """
    def collect(fields):
        pieces: List[str] = []
        for field in fields:
            pieces.extend(fragments.get(field, []))
        return pieces

    pieces = collect(HIGHLIGHT_BODY) or collect(HIGHLIGHT_IDENTITY)
    return " […] ".join(pieces) if pieces else None


def _as_list(value) -> Optional[List[str]]:
    """Normalises a field that is a string for a building and a list for an architect."""
    if value is None:
        return None
    return value if isinstance(value, list) else [value]


def _format_hit(hit: dict) -> dict:
    source = hit.get("_source", {})
    return {
        # id and name repeat the field names of the other endpoints, so the front can display a
        # search result like an index entry
        "id": source.get("entity_id"),
        "name": source.get("label") or source.get("title"),
        "legacy_id": source.get("legacy_id"),
        "entity_type": source.get("entity_type"),
        "town": _as_list(source.get("town")),
        "building_type": _as_list(source.get("building_type")),
        "architects": _as_list(source.get("architects")),
        "total_buildings": source.get("total_buildings"),
        "total_architects": source.get("total_architects"),
        "score": hit.get("_score"),
        "highlight": _format_highlight(hit.get("highlight", {})),
    }


def _buckets(aggs: dict, name: str) -> List[dict]:
    """Reads a facet, whether at the top level or under the "kept" aggregation."""
    source = aggs.get("kept", aggs)
    return [
        {"value": bucket["key"], "total": bucket["doc_count"]}
        for bucket in source.get(name, {}).get("buckets", [])
    ]


def _format_facets(aggs: dict) -> Dict[str, List[dict]]:
    facets_out = {name: _buckets(aggs, name) for name in RESULT_FACETS}
    facets_out["entity_type"] = [
        {"value": bucket["key"], "total": bucket["doc_count"]}
        for bucket in aggs.get("entity_type", {}).get("buckets", [])
    ]
    initials_source = aggs.get("initials", aggs)
    facets_out[INITIAL_FACET] = [
        {"value": bucket["key"], "total": bucket["doc_count"]}
        for bucket in initials_source.get(INITIAL_FACET, {}).get("buckets", [])
    ]
    return facets_out


def _format_truncated(aggs: dict) -> Dict[str, bool]:
    """Says, for each facet, whether values remain beyond those returned.

    Without it a list capped at thirty values presents itself as the complete list.
    """
    source = aggs.get("kept", aggs)
    return {
        name: bool(source.get(name, {}).get("sum_other_doc_count", 0))
        for name in RESULT_FACETS
    }


# ---------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------

def search(
    q: Optional[str] = None,
    page: int = 1,
    size: int = 20,
    entity_types: Optional[Sequence[str]] = None,
    town: Optional[str] = None,
    building_type: Optional[str] = None,
    architect_id: Optional[int] = None,
    letter: Optional[str] = None,
    sort: Optional[str] = None,
    order: Optional[str] = None,
    highlight: bool = True,
    facets: bool = True,
    name: Optional[str] = None,
    town_like: Optional[str] = None,
) -> dict:
    """Paginated search.

    Returns the page shape of the other endpoints — items, total, page, size, pages — plus the
    facets. `total` counts the notices kept; `facets.entity_type` counts every type.
    """
    client = get_client()
    index = index_name()

    # with no term there is no relevance to rank: the default order is alphabetical
    if sort is None:
        sort = "score" if q else "name"
    if order is None:
        order = "asc" if sort == "name" else "desc"

    sort_field = SORTS.get(sort, "_score")
    direction = "asc" if order == "asc" else "desc"
    sort_clauses = [{sort_field: {"order": direction}}]
    if sort_field != "_score":
        # on equal names, the order stays stable from page to page
        sort_clauses.append({"entity_id": {"order": "asc"}})

    body = {
        "query": build_query(q, town, building_type, architect_id, name, town_like),
        "from": (page - 1) * size,
        "size": size,
        "sort": sort_clauses,
        "track_total_hits": True,
    }
    post_filter = build_post_filter(entity_types, letter)
    if post_filter:
        # post_filter: restricts the results without touching the top-level aggregations
        body["post_filter"] = post_filter
    if highlight and q:
        body["highlight"] = build_highlight()
    if facets:
        body["aggregations"] = build_aggregations(entity_types, letter)

    response = client.search(index=index, **body)

    total = response["hits"]["total"]["value"]
    return {
        "items": [_format_hit(hit) for hit in response["hits"]["hits"]],
        "total": total,
        "page": page,
        "size": size,
        "pages": (total + size - 1) // size if size else 0,
        "facets": _format_facets(response.get("aggregations", {})) if facets else {},
        "facets_truncated": _format_truncated(response.get("aggregations", {})) if facets else {},
        "took": response.get("took"),
    }
