import datetime
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi_pagination import add_pagination

from config import get_settings
from app.api.database import engine, SessionLocal, Base  # version synchrone


def create_app(env_name: str = None) -> FastAPI:
    """Create and configure a FastAPI app (synchronous mode)."""

    # ----------------------------------------------------
    # Load settings
    # ----------------------------------------------------
    settings = get_settings()

    # ----------------------------------------------------
    # tables created synchronously
    # ----------------------------------------------------
    print(f"✅ App starting in {settings.env.upper()} mode")
    print(f"Using database: {settings.database_uri}")
    # Base.metadata.create_all(bind=engine)
    print("✅ Database tables created")

    # ----------------------------------------------------
    # Create FastAPI app (no lifespan)
    # ----------------------------------------------------
    app = FastAPI(
        title="Répertoire des architectes diocésains du XIXe siècle - API",
        debug=settings.debug,
    )

    # ----------------------------------------------------
    # Attach database objects to app.state
    # ----------------------------------------------------
    app.state.db_engine = engine        # type: ignore[attr-defined]
    app.state.db_session = SessionLocal   # type: ignore[attr-defined]
    app.state.db_base = Base            # type: ignore[attr-defined]
    app.state.settings = settings   # type: ignore[attr-defined]

    # ----------------------------------------------------
    # Middleware
    # ----------------------------------------------------
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    add_pagination(app)

    # ----------------------------------------------------
    # Utilities
    # ----------------------------------------------------
    def format_datetime(value: str):
        if value:
            d = datetime.datetime.strptime(value, '%Y-%m-%d %H:%M:%S')
            return datetime.datetime.strftime(d, '%d/%m/%Y')
        return ""

    app.state.format_datetime = format_datetime  # type: ignore[attr-defined]

    # ----------------------------------------------------
    # Import models & routes
    # ----------------------------------------------------
    from app import models  # noqa: F401
    from app.api import routes as api_routes
    app.include_router(api_routes.router, prefix=settings.app_url_prefix or "/api")

    # ----------------------------------------------------
    # Root endpoint
    # ----------------------------------------------------
    @app.get("/")
    def root():
        return {
            "message": "Hello from FastAPI!",
            "environment": settings.env,
            "debug": settings.debug
        }

    return app
