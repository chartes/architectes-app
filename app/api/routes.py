# app/api/routes.py
import json
import sys

from fastapi import APIRouter, Request, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from fastapi.responses import JSONResponse

from app.api.api_utils import get_legacy_id, serialize_building
from app.api.database import get_db
from app.api.schemas import InfosOut
from app.models.models import Person, Building, Place, cf_table, builtBy_table

# Handle Python <3.6 compatibility (you probably don't need this anymore)
if sys.version_info < (3, 6):
    def json_loads(s):
        return json.loads(s.decode("utf-8")) if isinstance(s, bytes) else json.loads(s)
else:
    json_loads = json.loads

def get_settings_from_app(request: Request):
    return request.app.state.settings

# =======================================================
# Initialize router (FastAPI equivalent of Flask blueprint)
# =======================================================
router = APIRouter()


@router.get("/info", include_in_schema=False)
def get_app_info(
    request: Request,
    settings = Depends(get_settings_from_app)
):
    return JSONResponse({
        "app_url_prefix": settings.app_url_prefix,
        "database_uri": settings.database_uri,
        "client_host": request.client.host,
    })


# =======================================================
# Home page: totals and most cited entities
# =======================================================

@router.get("/infos", response_model=InfosOut, tags=["Infos"])
def get_infos(
    limit: int = Query(15, ge=1, le=100, description="Number of most cited architects/buildings"),
    db: Session = Depends(get_db),
):
    """Totals and the most cited architects and buildings (home page of the original site)."""
    total_cited = func.count().label("total")

    # architects most cited by the other notices
    most_cited_architects = db.execute(
        select(Person, total_cited)
        .join(cf_table, cf_table.c.architecte2 == Person.id)
        .group_by(Person.id)
        .order_by(total_cited.desc(), Person.id)
        .limit(limit)
    ).all()

    # buildings with the largest number of architects
    most_cited_buildings = db.execute(
        select(Building, total_cited)
        .join(builtBy_table, builtBy_table.c.batiment == Building.id)
        .group_by(Building.id)
        .order_by(total_cited.desc(), Building.id)
        .limit(limit)
    ).all()

    return {
        "total_architects": db.scalar(select(func.count()).where(Person.isArchi.is_(True))),
        "total_persons": db.scalar(select(func.count()).where(Person.isArchi.is_(False))),
        "total_buildings": db.scalar(select(func.count()).select_from(Building)),
        "total_places": db.scalar(select(func.count()).select_from(Place)),
        "most_cited_architects": [
            {"id": p.id, "name": p.name, "legacy_id": get_legacy_id(db, p.id), "total": total}
            for p, total in most_cited_architects
        ],
        "most_cited_buildings": [
            {**serialize_building(b), "total": total} for b, total in most_cited_buildings
        ],
    }


# =======================================================
# Import submodules (like Flask did)
# =======================================================

from app.api.person import routes as person_routes  # noqa: E402,F401
from app.api.building import routes as building_routes  # noqa: E402,F401
from app.api.place import routes as place_routes  # noqa: E402,F401
from app.api.search import routes as search_routes  # noqa: E402,F401
