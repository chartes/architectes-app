import argparse
import os
import uvicorn

from config import ENV_NAMES, load_environment

# -------------------------------
# Parse command-line arguments
# -------------------------------
parser = argparse.ArgumentParser(description="FastAPI app for architectes")
parser.add_argument('--config', type=str, choices=ENV_NAMES, default='staging',
                    help="/".join(ENV_NAMES) + " to select .env file, default=staging")
# parse_known_args: tolerate extra arguments (e.g. when imported by uvicorn/gunicorn)
args, _ = parser.parse_known_args()

# -------------------------------
# Determine environment
# -------------------------------
env = os.environ.get("SERVER_ENV_CONFIG") or args.config
print("Selected environment: ", env)

# -------------------------------
# Load the .env file corresponding to this environment
# and set ENV so get_settings() picks the correct config
# -------------------------------
load_environment(env)

# -------------------------------
# Create FastAPI app
# -------------------------------
# Imported only now: the database engine is built from the settings at import time,
# so the .env file and ENV must be loaded first.
from app import create_app  # noqa: E402

app = create_app(env_name=env)

# -------------------------------
# Run Uvicorn if executed directly
# -------------------------------
if __name__ == "__main__":
    uvicorn.run("flask_app:app", host="0.0.0.0", port=5000, reload=True)
