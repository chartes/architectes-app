from typing import List, Literal, Optional

from fastapi import HTTPException, Query
from fastapi_pagination.ext.sqlalchemy import paginate
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload, Session

from app.api.api_utils import (
    LargePage,
    contains,
    filter_contains,
    serialize_architect,
    serialize_building,
    sort_by_name,
    unaccent,
)
from app.api.database import get_db
from app.api.routes import router, Depends
from app.api.schemas import BuildingOut, ValueCount
from app.models.models import Building, builtBy_table


"""
===========================
    Building
===========================
"""

def _total_architects_expr():
    return (
        select(func.count())
        .where(builtBy_table.c.batiment == Building.id)
        .correlate(Building)
        .scalar_subquery()
    )


def _serialize_building_detail(db: Session, building: Building) -> dict:
    architects = sort_by_name(building.architectes)
    return {
        **serialize_building(building),
        "architects": [serialize_architect(db, a) for a in architects],
        "total_architects": len(architects),
    }


def _restrict(stmt, q=None, town=None, type=None, architect_id=None):
    """The filters of the buildings index, shared with the value counts.

    Written once so that a list of values and the table it filters never disagree on what they
    count.
    """
    if q:
        stmt = stmt.where(or_(
            contains(Building.town, q),
            contains(Building.type, q),
            contains(Building.placename, q),
        ))
    if town:
        stmt = stmt.where(Building.town == town)
    if type:
        stmt = stmt.where(Building.type == type)
    if architect_id is not None:
        stmt = stmt.where(Building.architectes.any(id=architect_id))
    return stmt


def _value_counts(db: Session, column, like, limit, **filters):
    """Values of a column with their counts, within the current selection.

    A list never filters on itself: the types are counted under the chosen town, not under the
    chosen type, so that another type can still be picked. Standard facet behaviour.
    """
    stmt = (
        select(column.label("value"), func.count().label("total"))
        .where(column.isnot(None))
        .group_by(column)
        .order_by(unaccent(column))
    )
    stmt = _restrict(stmt, **filters)
    # `like` filters the values themselves (autocompletion); the rest is the current selection
    stmt = filter_contains(stmt, column, like)
    if limit:
        stmt = stmt.limit(limit)
    return [{"value": row.value, "total": row.total} for row in db.execute(stmt).all()]


@router.get("/buildings", response_model=LargePage[BuildingOut], tags=["Buildings"])
def api_get_buildings(
    q: Optional[str] = Query(None, description="Part of the town, type or name (accent and case insensitive)"),
    town: Optional[str] = Query(None, description="Exact town"),
    type: Optional[str] = Query(None, description="Exact building type"),
    architect_id: Optional[int] = Query(None, description="Only buildings of this architect"),
    sort: Literal["town", "type", "placename", "architects"] = Query("town", description="Sort column"),
    order: Literal["asc", "desc"] = Query("asc"),
    db: Session = Depends(get_db),
):
    """Index of the buildings with their architects (sortable like the table of the original site)."""
    stmt = select(Building).options(selectinload(Building.architectes))
    stmt = _restrict(stmt, q=q, town=town, type=type, architect_id=architect_id)

    columns = {
        "town": unaccent(Building.town),
        "type": unaccent(func.coalesce(Building.type, "")),
        "placename": unaccent(func.coalesce(Building.placename, "")),
        "architects": _total_architects_expr(),
    }
    first = columns[sort]
    stmt = stmt.order_by(first.desc() if order == "desc" else first.asc())
    # then the default order of the original index
    stmt = stmt.order_by(*[c for key, c in columns.items() if key not in (sort, "architects")], Building.id)

    return paginate(db, stmt, transformer=lambda items: [_serialize_building_detail(db, b) for b in items])


@router.get("/buildings/types", response_model=List[ValueCount], tags=["Buildings"])
def api_get_building_types(
    q: Optional[str] = Query(None, description="Part of the type"),
    search: Optional[str] = Query(None, description="Current free search of the index"),
    town: Optional[str] = Query(None, description="Count within this town only"),
    architect_id: Optional[int] = Query(None, description="Count within this architect's buildings only"),
    limit: Optional[int] = Query(None, ge=1),
    db: Session = Depends(get_db),
):
    """Building types with the number of buildings for each, within the current selection.

    The type itself is not a filter here: the list keeps every type so that another one can be
    chosen.
    """
    return _value_counts(db, Building.type, q, limit, q=search, town=town, architect_id=architect_id)


@router.get("/buildings/towns", response_model=List[ValueCount], tags=["Buildings"])
def api_get_building_towns(
    q: Optional[str] = Query(None, description="Part of the town"),
    search: Optional[str] = Query(None, description="Current free search of the index"),
    type: Optional[str] = Query(None, description="Count within this building type only"),
    architect_id: Optional[int] = Query(None, description="Count within this architect's buildings only"),
    limit: Optional[int] = Query(None, ge=1),
    db: Session = Depends(get_db),
):
    """Towns with the number of buildings for each, within the current selection."""
    return _value_counts(db, Building.town, q, limit, q=search, type=type, architect_id=architect_id)


@router.get("/buildings/{building_id}", response_model=BuildingOut, tags=["Buildings"])
def api_get_building(building_id: int, db: Session = Depends(get_db)):
    """Building with its architects."""
    stmt = (
        select(Building)
        .where(Building.id == building_id)
        .options(selectinload(Building.architectes))
    )
    building = db.execute(stmt).scalars().first()
    if building is None:
        raise HTTPException(status_code=404, detail=f"Building {building_id} not found")
    return _serialize_building_detail(db, building)
