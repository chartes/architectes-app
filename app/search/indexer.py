"""Index building: one document per notice of the directory.

Four kinds of entity are indexed, told apart by the ``entity_type`` field: ``architect``, the
published architects with their biography and bibliography; ``person``, the persons cited by
those notices, who have none of their own; ``building``, with town, type and dedication; and
``place``, of looser granularity than buildings.

Notice text is HTML (cross-references, italics, notes). It is reduced to plain text before
indexing, so that the highlighted fragments returned by the search are clean text rather than
pieces of tags cut in the middle.
"""

import html
import re
from typing import Dict, Iterable, Iterator, List, Optional

import bleach
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from unidecode import unidecode

from app.api.api_utils import building_label, get_legacy_id
from app.models.models import Building, Person, Place

ESPACES = re.compile(r"\s+")


def plain_text(value: Optional[str]) -> str:
    """Reduces a fragment of HTML notice to plain text.

    bleach strips the tags while escaping entities; html.unescape puts them back, so that an
    apostrophe comes out as itself and not as "&#x27;".
    """
    if not value:
        return ""
    stripped = bleach.clean(value, tags=[], attributes=[], strip=True)
    return ESPACES.sub(" ", html.unescape(stripped)).strip()


# ---------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------

def document_id(entity_type: str, entity_id: int) -> str:
    """Document id, prefixed by type: the four tables have their own id series."""
    return f"{entity_type}-{entity_id}"


def initial(title: Optional[str]) -> Optional[str]:
    """Folded initial of the title, for the letter bar: "Édifice" gives E.

    A title that does not start with a letter gets none: it appears under no initial rather than
    under a wrong one.
    """
    for char in unidecode(title or ""):
        if char.isalpha():
            return char.upper()
    return None


def person_document(db: Session, person: Person) -> dict:
    """Document of an architect or a cited person."""
    architecte = bool(person.isArchi)
    doc = {
        "entity_type": "architect" if architecte else "person",
        "entity_id": person.id,
        "title": person.name,
        "label": person.name,
        "initial": initial(person.name),
    }
    if architecte:
        doc["legacy_id"] = get_legacy_id(db, person.id)
        doc["biography"] = plain_text(person.biography)
        doc["bibliography"] = plain_text(person.bibliography)
        batiments = list(person.batiments)
        doc["total_buildings"] = len(batiments)
        # towns and dedications of the buildings: searching "Bourges" must bring back the
        # architect who worked there, even if his biography does not name the town
        doc["town"] = sorted({b.town for b in batiments if b.town})
        doc["building_type"] = sorted({b.type for b in batiments if b.type})
        doc["placename"] = sorted({b.placename for b in batiments if b.placename})
    else:
        # a cited person has no notice: their context is the architects who cite them
        architectes = list(person.cited_by_architectes)
        doc["architects"] = [a.name for a in architectes]
        doc["architect_ids"] = [a.id for a in architectes]
    return doc


def building_document(db: Session, building: Building) -> dict:
    architectes = list(building.architectes)
    return {
        "entity_type": "building",
        "entity_id": building.id,
        "title": building_label(building),
        "label": building_label(building),
        "initial": initial(building_label(building)),
        "town": building.town,
        "building_type": building.type,
        "placename": building.placename,
        "architects": [a.name for a in architectes],
        "architect_ids": [a.id for a in architectes],
        "total_architects": len(architectes),
    }


def place_document(db: Session, place: Place) -> dict:
    architectes = list(place.architectes)
    detail = place.building_name or place.type
    title = ", ".join(part for part in (place.town, detail) if part) or (place.town or "")
    return {
        "entity_type": "place",
        "entity_id": place.id,
        "title": title,
        "label": title,
        "initial": initial(title),
        "town": place.town,
        "building_type": place.type,
        "placename": place.building_name,
        "architects": [a.name for a in architectes],
        "architect_ids": [a.id for a in architectes],
        "total_architects": len(architectes),
    }


# ---------------------------------------------------------------------
# Walking the database
# ---------------------------------------------------------------------

def iter_documents(db: Session, entity_types: Optional[Iterable[str]] = None) -> Iterator[dict]:
    """Yields the documents to index, in the order of the four types."""
    voulus = set(entity_types) if entity_types else {"architect", "person", "building", "place"}

    if {"architect", "person"} & voulus:
        stmt = (
            select(Person)
            .options(
                selectinload(Person.batiments),
                selectinload(Person.cited_by_architectes),
            )
            .order_by(Person.id)
        )
        for person in db.execute(stmt).scalars().all():
            type_attendu = "architect" if person.isArchi else "person"
            if type_attendu in voulus:
                yield person_document(db, person)

    if "building" in voulus:
        stmt = select(Building).options(selectinload(Building.architectes)).order_by(Building.id)
        for building in db.execute(stmt).scalars().all():
            yield building_document(db, building)

    if "place" in voulus:
        stmt = select(Place).options(selectinload(Place.architectes)).order_by(Place.id)
        for place in db.execute(stmt).scalars().all():
            yield place_document(db, place)


# ---------------------------------------------------------------------
# Bulk sending
# ---------------------------------------------------------------------

def bulk_operations(documents: Iterable[dict], index: str) -> Iterator[dict]:
    """Operations in the shape the _bulk API expects."""
    for doc in documents:
        yield {"index": {"_index": index, "_id": document_id(doc["entity_type"], doc["entity_id"])}}
        yield doc


def index_documents(
    db: Session,
    client,
    index: str,
    entity_types: Optional[Iterable[str]] = None,
    chunk_size: int = 500,
    progress=None,
) -> Dict[str, int]:
    """Indexes the documents in chunks. Returns the count per type and the errors met.

    Chunking is not needed at this scale, but it keeps the memory footprint constant should the
    corpus grow.
    """
    counts: Dict[str, int] = {}
    errors: List[str] = []
    chunk: List[dict] = []

    def send(chunk: List[dict]):
        if not chunk:
            return
        reponse = client.bulk(operations=list(bulk_operations(chunk, index)), refresh=False)
        if reponse.get("errors"):
            for item in reponse["items"]:
                detail = item.get("index", {})
                if detail.get("error"):
                    errors.append(f"{detail.get('_id')} : {detail['error'].get('reason')}")

    for doc in iter_documents(db, entity_types):
        chunk.append(doc)
        counts[doc["entity_type"]] = counts.get(doc["entity_type"], 0) + 1
        if len(chunk) >= chunk_size:
            send(chunk)
            if progress:
                progress(sum(counts.values()))
            chunk = []

    send(chunk)
    if progress:
        progress(sum(counts.values()))

    client.indices.refresh(index=index)
    counts["total"] = sum(v for k, v in counts.items() if k != "total")
    if errors:
        counts["errors"] = len(errors)
        for message in errors[:10]:
            print(f"   ⚠️  {message}")
    return counts
