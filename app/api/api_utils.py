# app/api/api_utils.py
"""
Helpers shared by the API routes: pagination, legacy identifiers, serialization.
"""

import re
from typing import Dict, Optional, TypeVar

from fastapi import Query
from fastapi_pagination import Page
from fastapi_pagination.customization import CustomizedPage, UseParamsFields
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from unidecode import unidecode

from app.models.models import Person, PersonEdit, Building, Place

T = TypeVar("T")

# Allow large pages: the original site displays whole indexes on a single page
LargePage = CustomizedPage[
    Page[T],
    UseParamsFields(size=Query(50, ge=1, le=1000, description="Page size")),
]


# =======================================================
# Accent-insensitive sorting & filtering
# (func.unaccent is registered on the SQLite connection, see app/api/database.py)
# =======================================================

def normalize_query(value: str) -> str:
    return unidecode(value).lower().strip()


def unaccent(column):
    return func.unaccent(column)


def contains(column, value: str):
    return unaccent(column).like(f"%{normalize_query(value)}%")


def filter_contains(stmt, column, value: Optional[str]):
    if value:
        stmt = stmt.where(contains(column, value))
    return stmt


def filter_letter(stmt, column, letter: Optional[str]):
    if letter:
        stmt = stmt.where(unaccent(column).like(f"{normalize_query(letter)}%"))
    return stmt


def initial_letter_expr(column):
    return func.upper(func.substr(unaccent(column), 1, 1))


# =======================================================
# Legacy identifiers
# =======================================================
# On the original site (elec.enc.sorbonne.fr/architectes/<n>), architects are
# numbered from 0 in the order of their database id. The links inside the
# biographies (<a href="432">) still use these numbers.
# The data is read-only, so the mapping is computed once per process.

_legacy_ids: Dict[str, Dict[int, int]] = {}


def _load_legacy_ids(db: Session):
    """Numbering of the original site: rank among the published architects, ordered by id.

    Persons promoted to architect afterwards (table person_edit, fed by the import of the
    validations) are excluded: the numbers of the original site must not move.
    """
    if not _legacy_ids:
        try:
            added = set(db.execute(
                select(PersonEdit.person_id).where(PersonEdit.added_as_architect.is_(True))
            ).scalars().all())
        except SQLAlchemyError:  # table absente : base non enrichie par l'import des validations
            db.rollback()
            added = set()
        ids = [i for i in db.execute(
            select(Person.id).where(Person.isArchi.is_(True)).order_by(Person.id)
        ).scalars().all() if i not in added]
        _legacy_ids["to_db"] = {legacy: db_id for legacy, db_id in enumerate(ids)}
        _legacy_ids["to_legacy"] = {db_id: legacy for legacy, db_id in enumerate(ids)}
    return _legacy_ids


def get_legacy_id(db: Session, person_id: int) -> Optional[int]:
    return _load_legacy_ids(db)["to_legacy"].get(person_id)


def get_id_from_legacy(db: Session, legacy_id: int) -> Optional[int]:
    return _load_legacy_ids(db)["to_db"].get(legacy_id)


LEGACY_LINK_RE = re.compile(r'<a href="(\d+)">')


def rewrite_legacy_links(db: Session, html: Optional[str]) -> Optional[str]:
    """Replace legacy architect links by links carrying the database id.

    <a href="432"> becomes <a href="/architects/575" data-architect-id="575">
    """
    if not html:
        return html
    to_db = _load_legacy_ids(db)["to_db"]

    def replace(match):
        db_id = to_db.get(int(match.group(1)))
        if db_id is None:
            return match.group(0)
        return f'<a href="/architects/{db_id}" data-architect-id="{db_id}">'

    return LEGACY_LINK_RE.sub(replace, html.strip())


# =======================================================
# Serialization
# =======================================================

def building_label(building: Building) -> str:
    """Label used on the original site, e.g. "Paris, cathédrale Notre-Dame"."""
    detail = building.placename or building.type
    return f"{building.town}, {detail}" if detail else building.town


def serialize_person(person: Person) -> dict:
    return {"id": person.id, "name": person.name}


def serialize_architect(db: Session, person: Person) -> dict:
    return {"id": person.id, "name": person.name, "legacy_id": get_legacy_id(db, person.id)}


def sort_by_name(persons):
    return sorted(persons, key=lambda p: (normalize_query(p.name), p.id))


def serialize_building(building: Building) -> dict:
    return {
        "id": building.id,
        "town": building.town,
        "type": building.type,
        "placename": building.placename,
        "label": building_label(building),
    }


def serialize_building_for_architect(db: Session, building: Building, architect_id: int) -> dict:
    data = serialize_building(building)
    data["co_architects"] = [
        serialize_architect(db, a) for a in sort_by_name(building.architectes) if a.id != architect_id
    ]
    return data


def sort_buildings(buildings):
    return sorted(
        buildings,
        key=lambda b: (normalize_query(b.town), normalize_query(b.type or ""), normalize_query(b.placename or ""), b.id),
    )


def serialize_place(place: Place) -> dict:
    return {
        "id": place.id,
        "town": place.town,
        "type": place.type,
        "building_name": place.building_name,
    }
