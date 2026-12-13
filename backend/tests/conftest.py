import atexit
import os
import sys
import uuid
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from dotenv import load_dotenv
from sqlalchemy.engine import make_url


BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_ROOT.parent
sys.path.insert(0, str(BACKEND_ROOT))

load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(BACKEND_ROOT / ".env")

database_url = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL")
if not database_url:
    raise RuntimeError("Set DATABASE_URL or TEST_DATABASE_URL before running the backend test suite")

schema_name = f"pytest_{uuid.uuid4().hex}"
psycopg_database_url = database_url.replace(
    "postgresql+psycopg://",
    "postgresql://",
    1,
)

if os.environ.get("TEST_DATABASE_URL"):
    test_database_url = os.environ["TEST_DATABASE_URL"]
else:
    url = make_url(database_url)
    with psycopg.connect(psycopg_database_url) as connection:
        connection.execute(
            psycopg.sql.SQL("CREATE SCHEMA {}").format(psycopg.sql.Identifier(schema_name))
        )
        connection.commit()

    test_database_url = url.set(
        query={
            **dict(url.query),
            "options": f"-csearch_path={schema_name}",
        }
    ).render_as_string(hide_password=False)

os.environ["DATABASE_URL"] = test_database_url
os.environ.setdefault("JWT_SECRET", "test-only-secret-key-at-least-32-characters")
os.environ.setdefault("SEED_ADMIN_PASSWORD", "TestOnlySeedPassword123!")

alembic_config = Config(str(BACKEND_ROOT / "alembic.ini"))
alembic_config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
command.upgrade(alembic_config, "head")

from app.seed import seed


seed()


def cleanup_test_schema() -> None:
    if os.environ.get("TEST_DATABASE_URL"):
        return
    with psycopg.connect(psycopg_database_url) as connection:
        connection.execute(
            psycopg.sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                psycopg.sql.Identifier(schema_name)
            )
        )
        connection.commit()


atexit.register(cleanup_test_schema)
