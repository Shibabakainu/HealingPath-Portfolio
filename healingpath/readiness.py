"""Read-only DB readiness; never create a missing SQLite database."""
from contextlib import closing
from functools import lru_cache
from pathlib import Path
import sqlite3
from sqlalchemy.engine import make_url
from .database import database_url


@lru_cache
def schema_head():
    from scripts.deployment import alembic_config
    from alembic.script import ScriptDirectory
    return set(ScriptDirectory.from_config(alembic_config()).get_heads())


def database_ready():
    try:
        url=make_url(database_url())
        if url.drivername!='sqlite':return False
        path=Path(url.database).resolve()
        if not path.is_file():return False
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=.5)) as connection:
            heads={r[0] for r in connection.execute('SELECT version_num FROM alembic_version')}
            return heads==schema_head() and connection.execute('PRAGMA quick_check(1)').fetchone()[0]=='ok'
    except Exception:return False  # Generic unavailable; no path, SQL or credentials in response.
