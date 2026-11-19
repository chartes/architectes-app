# app/api/schemas.py
"""
Pydantic models describing the API responses (used for serialization and the OpenAPI docs).
"""

from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# =======================================================
# Minimal representations (used inside other resources)
# =======================================================

class PersonMinimal(ORMModel):
    id: int
    name: str


class ArchitectMinimal(PersonMinimal):
    legacy_id: Optional[int] = None


class BuildingMinimal(ORMModel):
    id: int
    town: str
    type: Optional[str] = None
    placename: Optional[str] = None
    label: str


class PlaceMinimal(ORMModel):
    id: int
    town: Optional[str] = None
    type: Optional[str] = None
    building_name: Optional[str] = None


class BuildingWithCoArchitects(BuildingMinimal):
    co_architects: List[ArchitectMinimal] = []


# =======================================================
# Architects
# =======================================================

class ArchitectListItem(ArchitectMinimal):
    buildings: List[BuildingWithCoArchitects] = []


class ArchitectOut(ArchitectMinimal):
    biography: Optional[str] = None
    bibliography: Optional[str] = None
    buildings: List[BuildingWithCoArchitects] = []
    # architects cited in this notice ("Voir aussi")
    cites: List[ArchitectMinimal] = []
    # architects whose notices cite this one
    cited_by: List[ArchitectMinimal] = []
    # non-architect persons cited in this notice
    persons: List[PersonMinimal] = []
    places: List[PlaceMinimal] = []


# =======================================================
# Persons (non-architects)
# =======================================================

class PersonOut(PersonMinimal):
    # architects whose notices cite this person
    architects: List[ArchitectMinimal] = []


class PersonDetailOut(PersonMinimal):
    """One person, whichever kind: architects and cited persons share a single table.

    `is_architect` tells which half of the payload is filled: the notice (biography, buildings,
    citations) or the list of notices naming the person.
    """

    is_architect: bool
    legacy_id: Optional[int] = None
    # architect notice
    biography: Optional[str] = None
    bibliography: Optional[str] = None
    buildings: List[BuildingWithCoArchitects] = []
    cites: List[ArchitectMinimal] = []
    cited_by: List[ArchitectMinimal] = []
    persons: List[PersonMinimal] = []
    places: List[PlaceMinimal] = []
    # cited person
    architects: List[ArchitectMinimal] = []


# =======================================================
# Buildings & places
# =======================================================

class BuildingOut(BuildingMinimal):
    architects: List[ArchitectMinimal] = []
    total_architects: int


class PlaceOut(PlaceMinimal):
    architects: List[ArchitectMinimal] = []


# =======================================================
# Misc
# =======================================================

class LetterCount(BaseModel):
    letter: str
    total: int


class ValueCount(BaseModel):
    value: str
    total: int


class CitedArchitect(ArchitectMinimal):
    total: int


class CitedBuilding(BuildingMinimal):
    total: int


# =======================================================
# Recherche plein texte
# =======================================================

class SearchHit(BaseModel):
    """One search result.

    id and name repeat the field names of the indexes, so a result displays like a notice;
    entity_type says which endpoint it points to (architects, persons, buildings, places).
    """

    id: int
    name: str
    entity_type: str
    legacy_id: Optional[int] = None
    town: Optional[List[str]] = None
    building_type: Optional[List[str]] = None
    # for a building, a place or a cited person: the architects attached to it
    architects: Optional[List[str]] = None
    total_buildings: Optional[int] = None
    total_architects: Optional[int] = None
    score: Optional[float] = None
    # fragments of the notice text, the searched word wrapped in <mark>
    highlight: Optional[str] = None


class SearchOut(BaseModel):
    """A page of results, shaped like the indexes, plus the facets."""

    items: List[SearchHit]
    total: int
    page: int
    size: int
    pages: int
    # entity_type counts every type whatever the restriction asked for (pivots); town and
    # building_type only cover the notices kept (filters)
    facets: Dict[str, List[ValueCount]] = {}
    # per facet: true when values remain beyond those returned (capped list)
    facets_truncated: Dict[str, bool] = {}
    # search duration on the Elasticsearch side, in milliseconds
    took: Optional[int] = None


class SearchStatusOut(BaseModel):
    enabled: bool
    configured: bool
    reachable: bool
    index: str
    index_exists: bool
    entity_types: List[str]


class InfosOut(BaseModel):
    total_architects: int
    total_persons: int
    total_buildings: int
    total_places: int
    most_cited_architects: List[CitedArchitect]
    most_cited_buildings: List[CitedBuilding]
