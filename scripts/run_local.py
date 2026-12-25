"""Serve the portfolio on loopback with its own local database."""
import argparse
import os
from pathlib import Path

import uvicorn
from alembic import command

from scripts.build_public import build
from scripts.deployment import alembic_config

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-providers", action="store_true",
                        help="Allow explicitly configured OpenAI and Google providers")
    args = parser.parse_args()
    if os.getenv("RENDER") == "true" or os.getenv("HEALINGPATH_ENVIRONMENT") == "production":
        parser.error("This launcher is for local development only.")
    if not args.with_providers:
        for key in ("OPENAI_API_KEY", "GOOGLE_MAPS_BROWSER_API_KEY", "GOOGLE_MAPS_ROUTES_API_KEY"):
            os.environ.pop(key, None)
        os.environ["HEALINGPATH_TEXT_ANALYSIS_ENABLED"] = "false"
        os.environ["HEALINGPATH_ROUTES_ENABLED"] = "false"

    os.chdir(ROOT)
    database = ROOT / "runtime" / "portfolio.sqlite3"
    if database.is_symlink() or database.resolve() != database:
        parser.error("Expected a local runtime directory and database.")
    os.environ.update(
        HEALINGPATH_DATABASE_URL="sqlite:///" + database.as_posix(),
        HEALINGPATH_COOKIE_SECURE="false",
        HEALINGPATH_TRUSTED_ORIGINS="http://127.0.0.1:8000",
        HEALINGPATH_PROXY_MODE="direct",
    )
    build()
    if not database.exists():
        command.upgrade(alembic_config(), "head")
    from healingpath.readiness import database_ready
    if not database_ready():
        parser.error("Local database needs review. Back it up before migrating.")
    uvicorn.run("healingpath.deployment:app", host="127.0.0.1", port=8000,
                proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
