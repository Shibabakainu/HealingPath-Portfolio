"""Synthetic accounts only; every test uses an isolated migrated temporary DB."""
import json
import secrets
from datetime import timedelta
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import select, text, inspect, delete
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from healingpath.api import app
from healingpath.database import make_engine, get_db
from healingpath.db_models import Base, User, Profile, Invite, AuthSession, now
from healingpath.auth import digest
from healingpath.passwords import hasher, verify

ORIGIN='http://127.0.0.1:5500'
PASSWORD='synthetic passphrase only'
PROFILE=dict(green_pref=.25,water_pref=.5,open_pref=.75,max_accept_min=30,transport_mode='public_transport')

@pytest.fixture
def setup(tmp_path,monkeypatch):
    url='sqlite:///'+str(tmp_path/'isolated.db')
    monkeypatch.setenv('HEALINGPATH_DATABASE_URL',url);monkeypatch.setenv('HEALINGPATH_COOKIE_SECURE','false')
    command.upgrade(Config('alembic.ini'),'head');engine=make_engine(url)
    def db():
        with Session(engine,expire_on_commit=False) as session:yield session
    app.dependency_overrides[get_db]=db
    with TestClient(app) as client:
        yield client,engine
    app.dependency_overrides.pop(get_db);engine.dispose()

def bootstrap(client):
    r=client.get('/api/auth/csrf');assert r.headers['cache-control']=='no-store'
    return {'Origin':ORIGIN,'X-CSRF-Token':r.json()['csrf_token']}

def invite(engine,expired=False):
    raw=secrets.token_urlsafe(32)
    with Session(engine) as db:
        db.add(Invite(token_digest=digest(raw),created_at=now()-timedelta(days=2),expires_at=now()+timedelta(hours=-1 if expired else 1)));db.commit()
    return raw

def register(client,engine,**changes):
    return client.post('/api/auth/register',headers=bootstrap(client),json={**dict(participant_username="user-"+secrets.token_hex(8),password=PASSWORD,initial_profile=PROFILE,consent_version='study-test-v1'),**changes})

def test_registration_rotation_and_no_raw_credentials(setup):
    c,e=setup;headers=bootstrap(c);old=c.cookies.get('healingpath-dev')
    r=c.post('/api/auth/register',headers=headers,json=dict(participant_username="demo-user",password=PASSWORD,initial_profile=PROFILE,consent_version='v1'))
    assert r.status_code==200 and r.json()['profile']['revision']==1
    assert old!=c.cookies.get('healingpath-dev')
    with Session(e) as db:
        u=db.scalar(select(User));assert u.password_hash.startswith('$argon2id$') and verify(u.password_hash,PASSWORD)
        assert not verify(u.password_hash,'wrong passphrase')
        a=db.scalar(select(AuthSession));assert a.token_digest==digest(c.cookies.get('healingpath-dev'))
        assert db.scalar(select(AuthSession).where(AuthSession.token_digest==digest(old))) is None
        assert db.scalar(select(Invite)) is None
        assert u.participant_username=='demo-user'
    assert PASSWORD not in r.text and 'password_hash' not in r.text and 'csrf_secret' not in r.text

@pytest.mark.parametrize('change', ['invalid','short','duplicate','weak','profile','obsolete_invite'])
def test_registration_rejections(setup,change):
    c,e=setup;data={}
    if change=='invalid':data['participant_username']='bad name!'
    if change=='short':data['participant_username']='ab'
    if change=='duplicate':
        assert register(c,e,participant_username='demo-user').status_code==200
        data['participant_username']=' DEMO-USER '
    if change=='weak':data['password']='short'
    if change=='profile':data['initial_profile']={**PROFILE,'green_pref':2}
    if change=='obsolete_invite':data['invitation_token']='x'*43
    assert register(c,e,**data).status_code==(409 if change=='duplicate' else 422)
    with Session(e) as db:assert len(db.scalars(select(User)).all())==(1 if change=='duplicate' else 0)

@pytest.mark.parametrize('origin,token',[(None,'valid'),('https://untrusted.example','valid'),(ORIGIN,None),(ORIGIN,'wrong'),(ORIGIN,'日本語')])
def test_csrf_rejection(setup,origin,token):
    c,e=setup;h=bootstrap(c)
    if origin is None:h.pop('Origin')
    else:h['Origin']=origin
    if token is None:h.pop('X-CSRF-Token')
    elif token!='valid':h['X-CSRF-Token']=token
    if token=='日本語':
        # HTTP headers are ASCII/Latin-1; exercise invalid byte-safe token instead.
        h['X-CSRF-Token']='\xff'
        h['X-CSRF-Token']='non-ascii-safe-invalid'
    assert c.post('/api/auth/logout',headers=h).status_code==403

def test_login_generic_logout_rehash(setup):
    c,e=setup;r=register(c,e);username=r.json()['participant_username']
    with Session(e) as db:
        from argon2 import PasswordHasher
        u=db.scalar(select(User));u.password_hash=PasswordHasher(time_cost=1).hash(PASSWORD);db.commit()
    assert c.post('/api/auth/logout',headers=bootstrap(c)).status_code==200
    assert c.get('/api/auth/me').status_code==401
    bodies=[]
    for user,pw in [(username,'incorrect passphrase'),('unknown-id',PASSWORD)]:
        r=c.post('/api/auth/login',headers=bootstrap(c),json={'participant_username':user,'password':pw});assert r.status_code==401;bodies.append(r.json())
    assert bodies[0]==bodies[1]
    assert c.post('/api/auth/login',headers=bootstrap(c),json={'participant_username':username,'password':PASSWORD}).status_code==200
    with Session(e) as db:assert not hasher.check_needs_rehash(db.scalar(select(User)).password_hash)
    assert c.get('/api/auth/me').json()['participant_username']==username
    raw=c.cookies.get('healingpath-dev');assert c.post('/api/auth/logout',headers=bootstrap(c)).status_code==200
    c.cookies.set('healingpath-dev',raw);assert c.get('/api/auth/me').status_code==401


@pytest.mark.parametrize('username',['Demo_User','abc','a'*32])
def test_chosen_username_normalization_login_and_personalization_owner(setup,username):
    c,e=setup;r=register(c,e,participant_username=' '+username+' ')
    assert r.status_code==200 and r.json()['participant_username']==username.lower()
    assert c.get('/api/personalization').status_code==200
    with Session(e) as db:owner=db.scalar(select(User)).id
    assert c.post('/api/auth/logout',headers=bootstrap(c)).status_code==200
    assert c.post('/api/auth/login',headers=bootstrap(c),json=dict(participant_username=username.upper(),password=PASSWORD)).status_code==200
    with Session(e) as db:assert db.scalar(select(AuthSession).where(AuthSession.user_id.is_not(None))).user_id==owner
    assert c.get('/api/personalization').status_code==200


@pytest.mark.parametrize('username',['a'*33,'_name','-name','bad/name','日本語',123,None])
def test_invalid_chosen_username_rejected(setup,username):
    c,e=setup;assert register(c,e,participant_username=username).status_code==422

@pytest.mark.parametrize('kind',['expiry','idle','absolute'])
def test_session_expiration(setup,kind):
    c,e=setup;register(c,e)
    with Session(e) as db:
        row=db.scalar(select(AuthSession))
        if kind=='expiry':row.expires_at=now()-timedelta(seconds=1)
        if kind=='idle':row.last_seen_at=now()-timedelta(minutes=31)
        if kind=='absolute':row.created_at=now()-timedelta(hours=9)
        db.commit()
    assert c.get('/api/auth/me').status_code==401

def test_profile_ownership_revision_delete(setup):
    c,e=setup;assert c.get('/api/profile').status_code==401
    first=register(c,e).json()['participant_username'];first_cookie=c.cookies.get('healingpath-dev')
    c.cookies.clear()  # Independent browser retains the first user's server session.
    second=register(c,e).json()['participant_username'];assert first!=second
    r=c.put('/api/profile',headers=bootstrap(c),json={**PROFILE,'green_pref':.9,'expected_revision':1});assert r.json()['revision']==2
    assert c.put('/api/profile',headers=bootstrap(c),json={**PROFILE,'expected_revision':1}).status_code==409
    assert c.put('/api/profile',headers=bootstrap(c),json={**PROFILE,'expected_revision':2,'user_id':'foreign'}).status_code==422
    c.cookies.clear();c.cookies.set('healingpath-dev',first_cookie);assert c.get('/api/profile').json()['green_pref']==.25
    assert c.request('DELETE','/api/auth/me',headers=bootstrap(c),json={'password':'incorrect passphrase'}).status_code==401
    assert c.request('DELETE','/api/auth/me',headers=bootstrap(c),json={'password':PASSWORD}).status_code==200
    with Session(e) as db:
        assert len(db.scalars(select(User)).all())==1
        assert len(db.scalars(select(Profile)).all())==1
        assert len(db.scalars(select(AuthSession)).all())==1

@pytest.mark.parametrize('value',[float('nan'),float('inf'),-1,2,True,'high'])
def test_profile_invalid(setup,value):
    c,e=setup;register(c,e)
    r=c.put('/api/profile',headers={**bootstrap(c),'Content-Type':'application/json'},content=json.dumps({**PROFILE,'green_pref':value,'expected_revision':1}))
    assert r.status_code==422 and 'input' not in r.text

def test_migration_schema_constraints(setup):
    c,e=setup
    with e.connect() as conn:
        assert conn.scalar(text('PRAGMA foreign_keys'))==1
        assert set(inspect(conn).get_table_names())==set(Base.metadata.tables)|{'alembic_version'}
        assert compare_metadata(MigrationContext.configure(conn),Base.metadata)==[]
    register(c,e);invite(e)
    with Session(e) as db:
        u=db.scalar(select(User));db.add(User(participant_username=u.participant_username,password_hash='test-hash',consent_version='v1'))
        with pytest.raises(IntegrityError):db.commit()
        db.rollback()
        p=db.scalar(select(Profile));p.revision=0
        with pytest.raises(IntegrityError):db.commit()
        db.rollback()
        i=db.scalar(select(Invite));db.add(Invite(token_digest=i.token_digest,expires_at=now()+timedelta(hours=1)))
        with pytest.raises(IntegrityError):db.commit()
        db.rollback()
        a=db.scalar(select(AuthSession));db.add(AuthSession(token_digest=a.token_digest,csrf_secret=b'x'*32,expires_at=now()+timedelta(hours=1)))
        with pytest.raises(IntegrityError):db.commit()
        db.rollback()
        db.add(Invite(token_digest=b'x'*32,expires_at=now()+timedelta(hours=1),redeemed_at=now()))
        with pytest.raises(IntegrityError):db.commit()

def test_cookie_secure_default(setup,monkeypatch):
    c,e=setup;monkeypatch.delenv('HEALINGPATH_COOKIE_SECURE',raising=False)
    r=c.get('/api/auth/csrf');cookie=r.headers['set-cookie']
    assert '__Host-healingpath=' in cookie and 'Secure' in cookie and 'HttpOnly' in cookie and 'SameSite=lax' in cookie and 'Domain=' not in cookie


def test_concurrent_username_has_one_winner(setup):
    from concurrent.futures import ThreadPoolExecutor
    c,e=setup;token=invite(e)
    clients=[TestClient(app),TestClient(app)]
    headers=[bootstrap(client) for client in clients]
    def attempt(i):
        return clients[i].post('/api/auth/register',headers=headers[i],json=dict(participant_username="demo-user",password=PASSWORD,initial_profile=PROFILE,consent_version='v1')).status_code
    try:
        with ThreadPoolExecutor(2) as pool:statuses=list(pool.map(attempt,[0,1]))
        assert sorted(statuses)==[200,409]
        with Session(e) as db:assert len(db.scalars(select(User)).all())==1
    finally:
        for client in clients:client.close()


@pytest.mark.parametrize('field,value',[('max_accept_min',0),('max_accept_min',float('inf')),('max_accept_min',float('nan')),('transport_mode','flying'),('expected_revision',True)])
def test_other_profile_fields(setup,field,value):
    c,e=setup;register(c,e)
    body={**PROFILE,'expected_revision':1,field:value}
    assert c.put('/api/profile',headers={**bootstrap(c),'Content-Type':'application/json'},content=json.dumps(body)).status_code==422


def test_public_server_rejects_private_paths():
    import threading
    from http.server import ThreadingHTTPServer
    from urllib.request import urlopen
    from urllib.error import HTTPError
    from scripts.serve_frontend import PublicHandler
    server=ThreadingHTTPServer(('127.0.0.1',0),PublicHandler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        base='http://127.0.0.1:'+str(server.server_port)
        assert urlopen(base+'/login.html').status==200
        for name in ['runtime/healingpath.db','.env','.git/config','docs/phase_4_4b2_journey.md','data/journey_metadata_candidate.json','../requirements.txt']:
            with pytest.raises(HTTPError) as err:urlopen(base+'/'+name)
            assert err.value.code==404
    finally:server.shutdown();server.server_close();thread.join()


@pytest.mark.parametrize('step',[-1,1])
def test_numeric_profile_and_temporary_text_steps_do_not_persist(setup,step):
    from healingpath.text_analysis import get_text_analyzer
    c,e=setup
    values={**PROFILE,'green_pref':.55,'water_pref':.60,'open_pref':.65}
    assert register(c,e,initial_profile=values).status_code==200
    before=c.get('/api/profile').json()
    class Analyzer:
        provider,model,timeout_seconds='fake','precision-test',1
        async def analyze(self,text):
            return dict(stress_step=0,fatigue_step=0,social_step=0,green_pref_step=step,water_pref_step=step,open_pref_step=step)
    app.dependency_overrides[get_text_analyzer]=Analyzer
    try:
        body=c.post('/api/recommendations',json={'state':{'stress_level':5,'cognitive_fatigue':5,'social_need':0},'profile':{k:before[k] for k in ('green_pref','water_pref','open_pref')},'max_accept_min':before['max_accept_min'],'emotion_text':'synthetic precision fixture'}).json()
        for key in ('green_pref','water_pref','open_pref'):
            assert body['analysis']['effective_profile'][key]==pytest.approx(before[key]+step*.25)
        assert c.get('/api/profile').json()==before
    finally:app.dependency_overrides.pop(get_text_analyzer,None)
