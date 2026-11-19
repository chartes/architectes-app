from typing import List, Optional

from fastapi import HTTPException, Query
from fastapi_pagination.ext.sqlalchemy import paginate
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload, Session

from app.api.api_utils import (
    LargePage,
    filter_contains,
    filter_letter,
    get_id_from_legacy,
    initial_letter_expr,
    rewrite_legacy_links,
    serialize_architect,
    serialize_building_for_architect,
    serialize_person,
    serialize_place,
    sort_buildings,
    sort_by_name,
    unaccent,
)
from app.api.database import get_db
from app.api.routes import router, Depends
from app.api.schemas import ArchitectListItem, ArchitectOut, LetterCount, PersonDetailOut, PersonOut
from app.models.models import Person, Building, personRef_table


def _letters(db: Session, is_archi: bool):
    letter = initial_letter_expr(Person.name).label("letter")
    rows = db.execute(
        select(letter, func.count().label("total"))
        .where(Person.isArchi.is_(is_archi))
        .group_by(letter)
        .order_by(letter)
    ).all()
    return [{"letter": row.letter, "total": row.total} for row in rows]


"""
===========================
    Architects
===========================
"""

def _serialize_architect_detail(db: Session, archi: Person) -> dict:
    return {
        **serialize_architect(db, archi),
        "biography": rewrite_legacy_links(db, archi.biography),
        "bibliography": rewrite_legacy_links(db, archi.bibliography),
        "buildings": [serialize_building_for_architect(db, b, archi.id) for b in sort_buildings(archi.batiments)],
        "cites": [serialize_architect(db, a) for a in sort_by_name(archi.cites)],
        "cited_by": [serialize_architect(db, a) for a in sort_by_name(archi.cited_by)],
        "persons": [serialize_person(p) for p in sort_by_name(archi.cited_personnes)],
        "places": [serialize_place(p) for p in archi.lieux],
    }


def _get_architect(db: Session, architect_id: int) -> Person:
    stmt = (
        select(Person)
        .where(Person.id == architect_id, Person.isArchi.is_(True))
        .options(
            selectinload(Person.batiments).selectinload(Building.architectes),
            selectinload(Person.cites),
            selectinload(Person.cited_by),
            selectinload(Person.cited_personnes),
            selectinload(Person.lieux),
        )
    )
    archi = db.execute(stmt).scalars().first()
    if archi is None:
        raise HTTPException(status_code=404, detail=f"Architect {architect_id} not found")
    return archi


@router.get("/architects", response_model=LargePage[ArchitectListItem], tags=["Architects"])
def api_get_architects(
    name: Optional[str] = Query(None, description="Part of the name (accent and case insensitive)"),
    letter: Optional[str] = Query(None, min_length=1, max_length=1, description="Initial letter of the name"),
    db: Session = Depends(get_db),
):
    """Index of the architects, sorted by name, with their buildings and co-architects."""
    stmt = (
        select(Person)
        .where(Person.isArchi.is_(True))
        .options(selectinload(Person.batiments).selectinload(Building.architectes))
        .order_by(unaccent(Person.name), Person.id)
    )
    stmt = filter_contains(stmt, Person.name, name)
    stmt = filter_letter(stmt, Person.name, letter)

    def transformer(items):
        return [
            {
                **serialize_architect(db, archi),
                "buildings": [serialize_building_for_architect(db, b, archi.id) for b in sort_buildings(archi.batiments)],
            }
            for archi in items
        ]

    return paginate(db, stmt, transformer=transformer)


@router.get("/architects/letters", response_model=List[LetterCount], tags=["Architects"])
def api_get_architects_letters(db: Session = Depends(get_db)):
    """Initial letters of the architects' names, with the number of architects for each."""
    return _letters(db, is_archi=True)


@router.get("/architects/legacy/{legacy_id}", response_model=ArchitectOut, tags=["Architects"])
def api_get_architect_from_legacy_id(legacy_id: int, db: Session = Depends(get_db)):
    """Architect notice from its number on the original site (elec.enc.sorbonne.fr/architectes/<legacy_id>)."""
    architect_id = get_id_from_legacy(db, legacy_id)
    if architect_id is None:
        raise HTTPException(status_code=404, detail=f"Legacy architect {legacy_id} not found")
    return _serialize_architect_detail(db, _get_architect(db, architect_id))


@router.get("/architects/{architect_id}", response_model=ArchitectOut, tags=["Architects"])
def api_get_architect(architect_id: int, db: Session = Depends(get_db)):
    """Architect notice: biography, bibliography, buildings, citations, persons and places."""
    return _serialize_architect_detail(db, _get_architect(db, architect_id))


"""
===========================
    Persons (non-architects)
===========================
"""

def _serialize_person_detail(db: Session, person: Person) -> dict:
    return {
        **serialize_person(person),
        "architects": [serialize_architect(db, a) for a in sort_by_name(person.cited_by_architectes)],
    }


@router.get("/persons", response_model=LargePage[PersonOut], tags=["Persons"])
def api_get_persons(
    name: Optional[str] = Query(None, description="Part of the name (accent and case insensitive)"),
    letter: Optional[str] = Query(None, min_length=1, max_length=1, description="Initial letter of the name"),
    architect_id: Optional[int] = Query(None, description="Only persons cited by this architect"),
    db: Session = Depends(get_db),
):
    """Index of the persons (non-architects), sorted by name, with the architects citing them."""
    stmt = (
        select(Person)
        .where(Person.isArchi.is_(False))
        .options(selectinload(Person.cited_by_architectes))
        .order_by(unaccent(Person.name), Person.id)
    )
    stmt = filter_contains(stmt, Person.name, name)
    stmt = filter_letter(stmt, Person.name, letter)
    if architect_id is not None:
        stmt = stmt.where(Person.id.in_(
            select(personRef_table.c.person_id).where(personRef_table.c.architect_id == architect_id)
        ))

    return paginate(db, stmt, transformer=lambda items: [_serialize_person_detail(db, p) for p in items])


@router.get("/persons/letters", response_model=List[LetterCount], tags=["Persons"])
def api_get_persons_letters(db: Session = Depends(get_db)):
    """Initial letters of the persons' names, with the number of persons for each."""
    return _letters(db, is_archi=False)


@router.get("/persons/{person_id}", response_model=PersonDetailOut, tags=["Persons"])
def api_get_person(person_id: int, db: Session = Depends(get_db)):
    """One person, architect or not: architects and cited persons share a single table.

    An architect gets their notice (biography, bibliography, buildings, citations); anyone else
    gets the architects whose notices cite them. `is_architect` says which.
    """
    stmt = (
        select(Person)
        .where(Person.id == person_id)
        .options(selectinload(Person.cited_by_architectes))
    )
    person = db.execute(stmt).scalars().first()
    if person is None:
        raise HTTPException(status_code=404, detail=f"Person {person_id} not found")
    if person.isArchi:
        return {**_serialize_architect_detail(db, _get_architect(db, person_id)), "is_architect": True}
    return {**_serialize_person_detail(db, person), "is_architect": False}
