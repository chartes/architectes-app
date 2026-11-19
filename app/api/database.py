# app/api/database.py

from sqlalchemy import create_engine, event, MetaData
from sqlalchemy.orm import declarative_base, sessionmaker
from unidecode import unidecode
from config import get_settings

# ========================================================
# Configuration et nommage
# ========================================================

naming_convention = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(column_0_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

Base = declarative_base(metadata=MetaData(naming_convention=naming_convention))

settings = get_settings()

# e.g. "sqlite:///db/architectes.local.sqlite"
DATABASE_URI = settings.database_uri

# ========================================================
# Engine and session
# ========================================================

engine = create_engine(
    DATABASE_URI,
    echo=settings.db_echo,
    future=True,
)


def normalize_text(value):
    """Lowercase and strip accents, used for accent-insensitive sorting and filtering."""
    if value is None:
        return None
    return unidecode(value).lower()


if engine.dialect.name == "sqlite":
    @event.listens_for(engine, "connect")
    def _register_sqlite_functions(dbapi_connection, connection_record):
        # SQL function usable in queries: func.unaccent(Person.name)
        dbapi_connection.create_function("unaccent", 1, normalize_text, deterministic=True)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)

# ========================================================
# One session per request
# ========================================================

def get_db():
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
