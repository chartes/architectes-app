"""
Application configuration for FastAPI.
Preserves Flask-style config classes (LocalConfig, DevelopmentConfig, etc.)
while using Pydantic for environment variable handling.

Values are read from the environment when the settings are instantiated,
so the matching .env file must be loaded before calling get_settings().
"""

import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


# ---------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------

basedir = os.path.abspath(os.path.dirname(__file__))


# ---------------------------------------------------------------------
# Base configuration class
# ---------------------------------------------------------------------

class BaseConfig(BaseSettings):
    """Base configuration class shared by all environments."""
    env: str = "production"
    debug: bool = False

    secret_key: Optional[str] = None
    app_url_prefix: Optional[str] = None

    # Raw value of DATABASE_URI, see the database_uri property
    raw_database_uri: str = Field("db/app.sqlite", validation_alias="DATABASE_URI")
    db_echo: bool = False

    @property
    def database_uri(self) -> str:
        """Ensure SQLAlchemy URI is valid (adds sqlite:/// if missing)."""
        uri = self.raw_database_uri
        if uri and not uri.startswith(("sqlite:", "postgresql:", "mysql:", "oracle:")):
            # Build an absolute path inside project if only a filename is given
            full_path = os.path.join(basedir, uri)
            uri = f"sqlite:///{os.path.abspath(full_path)}"
        return uri

    sqlalchemy_track_modifications: bool = False

    # ------------------------------------------------------------------
    # Full-text search (Elasticsearch)
    # ------------------------------------------------------------------
    # URL of the instance shared by the ELEC projects. Left empty, search is disabled: the API
    # then answers 503 on /search and the rest keeps working.
    elasticsearch_url: Optional[str] = None
    # Index name, one per environment so that a local run never overwrites production
    elasticsearch_index: str = "architectes"
    # Folder of the index configuration files (_global.conf.json, architectes.conf.json)
    elasticsearch_config_dir: str = "elasticsearch"
    # Default page size of search results
    search_result_per_page: int = 20

    @property
    def elasticsearch_config_path(self) -> Path:
        """Chemin absolu du dossier de configuration de l'index."""
        directory = Path(self.elasticsearch_config_dir)
        return directory if directory.is_absolute() else Path(basedir) / directory

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # -----------------------------------------------------------------
    # Initialization hook (used at FastAPI startup)
    # -----------------------------------------------------------------
    def init_app(self, app=None):
        """Optional initialization logic per environment."""
        print(f"🔧 Initializing environment: {self.env}")
        if self.debug:
            print(f"   → DEBUG mode ON")
        if app:
            app.state.settings = self  # expose config to FastAPI app


# ---------------------------------------------------------------------
# Environment-specific configurations
# ---------------------------------------------------------------------

class DevelopmentConfig(BaseConfig):
    env: str = "development"
    debug: bool = True

    def init_app(self, app=None):
        print("🚧 THIS APP IS IN DEVELOPMENT MODE. YOU SHOULD NOT SEE THIS IN PRODUCTION.")
        super().init_app(app)


class LocalConfig(BaseConfig):
    env: str = "development"
    debug: bool = True

    def init_app(self, app=None):
        print("💻 THIS APP IS IN LOCAL DEV MODE. YOU SHOULD NOT SEE THIS IN PRODUCTION.")
        super().init_app(app)


class TestConfig(BaseConfig):
    env: str = "test"
    debug: bool = True

    def init_app(self, app=None):
        print("🧪 APP STARTED FROM TEST CONFIG")
        if app:
            app.state.testing = True
        super().init_app(app)


class StagingConfig(BaseConfig):
    env: str = "staging"
    debug: bool = False

    def init_app(self, app=None):
        print("🧭 Running in STAGING mode.")
        super().init_app(app)


class ProductionConfig(BaseConfig):
    env: str = "production"
    debug: bool = False

    def init_app(self, app=None):
        print("🚀 Running in PRODUCTION mode.")
        super().init_app(app)


# ---------------------------------------------------------------------
# Configuration mapping (Flask-style)
# ---------------------------------------------------------------------

config = {
    "local": LocalConfig,
    "dev": DevelopmentConfig,
    "staging": StagingConfig,
    "prod": ProductionConfig,
    "test": TestConfig,
}

# Environment names, each one with its <name>.env file
ENV_NAMES = list(config)


# ---------------------------------------------------------------------
# Environment loading
# ---------------------------------------------------------------------

def load_environment(env_name: str):
    """Load the <env_name>.env file and select the matching config class.

    Must be called before importing the app: the database engine is built
    from the settings at import time. Variables already set in the environment
    are not overridden by the .env file.
    """
    dotenv_path = Path(basedir) / f"{env_name}.env"
    if dotenv_path.exists():
        print(f"Loading environment variables from: {dotenv_path}")
        load_dotenv(dotenv_path)
    else:
        print(f"⚠️ No .env file found at {dotenv_path}, relying on OS environment variables.")
    os.environ["ENV"] = env_name


# ---------------------------------------------------------------------
# Factory to load settings dynamically
# ---------------------------------------------------------------------

def get_settings():
    """Return the right config class instance based on ENV env var."""
    env = os.getenv("ENV", "prod").lower()
    config_class = config.get(env, ProductionConfig)
    settings = config_class()  # Instantiate Pydantic model
    settings.init_app()        # Run environment-specific init
    return settings
