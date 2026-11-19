from typing import Optional

from fastapi import HTTPException, Query
from fastapi_pagination.ext.sqlalchemy import paginate
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload, Session

from app.api.api_utils import (
    LargePage,
    contains,
    serialize_architect,
    serialize_place,
    sort_by_name,
    unaccent,
)
from app.api.database import get_db
from app.api.routes import router, Depends
from app.api.schemas import PlaceOut
from app.models.models import Place, placeArchitect_table


"""
===========================
    Place
===========================
"""

def _serialize_place_detail(db: Session, place: Place) -> dict:
    return {
        **serialize_place(place),
        "architects": [serialize_architect(db, a) for a in sort_by_name(place.architectes)],
    }


@router.get("/places", response_model=LargePage[PlaceOut], tags=["Places"])
def api_get_places(
    q: Optional[str] = Query(None, description="Part of the town, type or building name (accent and case insensitive)"),
    town: Optional[str] = Query(None, description="Exact town"),
    architect_id: Optional[int] = Query(None, description="Only places linked to this architect"),
    db: Session = Depends(get_db),
):
    """Index of the places mentioned in the notices, with their architects."""
    stmt = (
        select(Place)
        .options(selectinload(Place.architectes))
        .order_by(
            unaccent(func.coalesce(Place.town, "")),
            unaccent(func.coalesce(Place.type, "")),
            unaccent(func.coalesce(Place.building_name, "")),
            Place.id,
        )
    )
    if q:
        stmt = stmt.where(or_(
            contains(Place.town, q),
            contains(Place.type, q),
            contains(Place.building_name, q),
        ))
    if town:
        stmt = stmt.where(Place.town == town)
    if architect_id is not None:
        stmt = stmt.where(Place.id.in_(
            select(placeArchitect_table.c.lieu).where(placeArchitect_table.c.architecte == architect_id)
        ))

    return paginate(db, stmt, transformer=lambda items: [_serialize_place_detail(db, p) for p in items])


@router.get("/places/{place_id}", response_model=PlaceOut, tags=["Places"])
def api_get_place(place_id: int, db: Session = Depends(get_db)):
    """Place with its architects."""
    stmt = (
        select(Place)
        .where(Place.id == place_id)
        .options(selectinload(Place.architectes))
    )
    place = db.execute(stmt).scalars().first()
    if place is None:
        raise HTTPException(status_code=404, detail=f"Place {place_id} not found")
    return _serialize_place_detail(db, place)
