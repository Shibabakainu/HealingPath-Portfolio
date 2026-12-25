"""Lazy, request-scoped database access. Schema creation belongs to Alembic."""
import os
from functools import lru_cache
from pathlib import Path
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session


def database_url():
    return os.getenv('HEALINGPATH_DATABASE_URL') or 'sqlite:///'+str(Path(__file__).resolve().parent.parent/'runtime/healingpath.db')


def make_engine(url):
    engine = create_engine(url, echo=False, hide_parameters=True)
    if engine.dialect.name == 'sqlite':
        @event.listens_for(engine, 'connect')
        def foreign_keys(connection, record):
            connection.execute('PRAGMA foreign_keys=ON')
    return engine


@lru_cache
def get_engine():
    url = database_url()
    if url.startswith('sqlite:///'):
        Path(url[len('sqlite:///'):]).parent.mkdir(parents=True, exist_ok=True)
    return make_engine(url)


def get_db():
    with Session(get_engine(), expire_on_commit=False) as db:
        try:
            yield db
        finally:
            db.rollback()
