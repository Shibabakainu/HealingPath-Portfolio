"""Offline auth UI harness; isolated migrated temporary database, no production data."""
import os
import tempfile
import secrets
from pathlib import Path
from datetime import timedelta
from alembic import command
from alembic.config import Config
from sqlalchemy import select, update, func
from sqlalchemy.orm import Session
from journey_browser_api import app
from healingpath.database import get_db, make_engine
from healingpath.db_models import Invite, AuthSession, User, Profile, Experience, now
from healingpath.auth import digest

TEMP=tempfile.TemporaryDirectory(prefix='healingpath-auth-browser-')
os.environ['HEALINGPATH_DATABASE_URL']='sqlite:///'+str(Path(TEMP.name)/'test.db')
os.environ['HEALINGPATH_COOKIE_SECURE']='false'
command.upgrade(Config('alembic.ini'),'head')
engine=make_engine(os.environ['HEALINGPATH_DATABASE_URL'])

# Controlled learning failure after real feedback persistence, isolated harness only.
from healingpath import feedback as feedback_service
original_processor=feedback_service.process_feedback
processing_failure=False
def controlled_processor(*args):
    if processing_failure:raise RuntimeError('synthetic processing failure')
    return original_processor(*args)
feedback_service.process_feedback=controlled_processor
@app.post('/api/test-personalization')
def configure_personalization(body:dict):
    global processing_failure
    processing_failure=body.get('failure') is True
    return {'failure':processing_failure}
def db():
    with Session(engine,expire_on_commit=False) as session:yield session
app.dependency_overrides[get_db]=db

@app.post('/api/test-auth/invite')
def issue():
    token=secrets.token_urlsafe(32)
    with Session(engine) as db:
        db.add(Invite(token_digest=digest(token),expires_at=now()+timedelta(hours=1)));db.commit()
    return {'invitation':token}

@app.post('/api/test-auth/expire')
def expire():
    with Session(engine) as db:db.execute(update(AuthSession).values(expires_at=now()-timedelta(seconds=1)));db.commit()
    return {'expired':True}

@app.get('/api/test-auth')
def identity():
    with Session(engine) as db:return {'backend':'isolated-auth','users':db.scalar(select(func.count()).select_from(User)),'profiles':db.scalar(select(func.count()).select_from(Profile)),'experiences':db.scalar(select(func.count()).select_from(Experience))}
