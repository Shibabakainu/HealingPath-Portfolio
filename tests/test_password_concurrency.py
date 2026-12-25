"""Real guarded Argon2, disposable accounts; no credentials/worker telemetry endpoint."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import threading
import time
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select,text
from sqlalchemy.orm import Session
from healingpath.api import app
from healingpath import passwords
from healingpath.db_models import User,Profile,Invite
from test_auth import setup,register,bootstrap,invite,PASSWORD,PROFILE


class MeasuredHasher:
    def __init__(self,original,release):
        self.original=original;self.release=release;self.lock=threading.Lock()
        self.active=0;self.peak=0;self.entered=threading.Event()
    def perform(self,method,*args):
        with self.lock:
            self.active+=1;self.peak=max(self.peak,self.active);self.entered.set()
        try:
            assert self.release.wait(5)
            return getattr(self.original,method)(*args)
        finally:
            with self.lock:self.active-=1
    def verify(self,*args):return self.perform('verify',*args)
    def hash(self,*args):return self.perform('hash',*args)


def test_parameters_compatibility_and_hash_gate(monkeypatch):
    gate=passwords.PasswordGate(2);monkeypatch.setattr(passwords,'gate',gate)
    h=passwords.hasher
    assert (h.memory_cost,h.time_cost,h.parallelism,h.hash_len,h.salt_len)==(65536,3,4,32,16)
    encoded=passwords.hash_password(PASSWORD)
    assert passwords.verify(encoded,PASSWORD) and not passwords.verify(encoded,'incorrect passphrase')
    assert not passwords.verify('invalid encoded hash',PASSWORD)
    with gate.execution(),gate.execution():
        with pytest.raises(passwords.PasswordBusy):passwords.hash_password(PASSWORD)
        with pytest.raises(passwords.PasswordBusy):passwords.verify(encoded,PASSWORD)
    assert gate.active==0 and gate.peak==2
    assert passwords.verify(encoded,PASSWORD)


def test_fifteen_logins_saturate_without_queue_and_recover(setup,monkeypatch):
    c,engine=setup;username=register(c,engine).json()['participant_username']
    gate=passwords.PasswordGate(2);monkeypatch.setattr(passwords,'gate',gate)
    release=threading.Event();measured=MeasuredHasher(passwords.hasher,release)
    monkeypatch.setattr(passwords,'hasher',measured)
    clients=[TestClient(app) for _ in range(15)]
    headers=[bootstrap(client) for client in clients];barrier=threading.Barrier(15)
    def attempt(index):
        barrier.wait()
        return clients[index].post('/api/auth/login',headers=headers[index],
            json={'participant_username':username,'password':PASSWORD})
    try:
        with ThreadPoolExecutor(15) as pool:
            pending=[pool.submit(attempt,i) for i in range(15)]
            assert measured.entered.wait(3)
            deadline=time.monotonic()+3
            while sum(f.done() for f in pending)<13 and time.monotonic()<deadline:time.sleep(.01)
            assert sum(f.done() for f in pending)==13  # Immediate rejection, not 13 queued passwords.
            assert measured.active==2 and measured.peak==2 and gate.active==2
            for f in pending:
                if f.done():
                    response=f.result()
                    assert response.status_code==503 and response.json()=={'detail':'authentication_busy'}
                    assert response.headers['retry-after']=='1' and response.headers['cache-control']=='no-store'
            release.set();responses=[f.result(timeout=5) for f in pending]
        assert sorted(r.status_code for r in responses)==[200]*2+[503]*13
        assert gate.active==0 and measured.active==0 and measured.peak==2
        assert c.post('/api/auth/login',headers=bootstrap(c),json={'participant_username':username,'password':PASSWORD}).status_code==200
        with Session(engine) as db:
            assert len(db.scalars(select(User)).all())==len(db.scalars(select(Profile)).all())==1
            assert db.execute(text('PRAGMA integrity_check')).scalar()=='ok'
            assert db.execute(text('PRAGMA foreign_key_check')).all()==[]
    finally:
        release.set()
        for client in clients:client.close()


def test_exception_and_rehash_use_same_gate(setup,monkeypatch):
    c,engine=setup;username=register(c,engine).json()['participant_username']
    original=passwords.hasher;gate=passwords.PasswordGate(1);monkeypatch.setattr(passwords,'gate',gate)
    class Broken:
        def verify(self,*args):raise RuntimeError('private exception must not reach response')
        def hash(self,*args):raise RuntimeError('private exception must not reach response')
    monkeypatch.setattr(passwords,'hasher',Broken())
    response=c.post('/api/auth/login',headers=bootstrap(c),json={'participant_username':username,'password':PASSWORD})
    assert response.status_code==503 and response.json()=={'detail':'authentication_unavailable'}
    with pytest.raises(passwords.PasswordUnavailable):passwords.hash_password(PASSWORD)
    assert gate.active==0
    monkeypatch.setattr(passwords,'hasher',original)
    from argon2 import PasswordHasher
    with Session(engine) as db:
        user=db.scalar(select(User));user.password_hash=PasswordHasher(time_cost=1).hash(PASSWORD);db.commit()
    calls=[]
    class Measured:
        def verify(self,*args):calls.append(('verify',gate.active));return original.verify(*args)
        def hash(self,*args):calls.append(('hash',gate.active));return original.hash(*args)
    monkeypatch.setattr(passwords,'hasher',Measured())
    assert c.post('/api/auth/login',headers=bootstrap(c),json={'participant_username':username,'password':PASSWORD}).status_code==200
    assert calls==[('verify',1),('hash',1)] and gate.active==0
    with Session(engine) as db:assert not original.check_needs_rehash(db.scalar(select(User)).password_hash)


def test_registration_burst_creates_only_admitted_accounts(setup,monkeypatch):
    _,engine=setup;gate=passwords.PasswordGate(2);monkeypatch.setattr(passwords,'gate',gate)
    release=threading.Event();measured=MeasuredHasher(passwords.hasher,release)
    monkeypatch.setattr(passwords,'hasher',measured)
    clients=[TestClient(app) for _ in range(15)]
    headers=[bootstrap(c) for c in clients];tokens=[invite(engine) for _ in clients]
    barrier=threading.Barrier(15)
    def attempt(i):
        barrier.wait();return clients[i].post('/api/auth/register',headers=headers[i],json={
            'participant_username':'burst-'+str(i),'password':PASSWORD,'initial_profile':PROFILE,'consent_version':'synthetic-test'})
    try:
        with ThreadPoolExecutor(15) as pool:
            jobs=[pool.submit(attempt,i) for i in range(15)]
            deadline=time.monotonic()+3
            while sum(j.done() for j in jobs)<13 and time.monotonic()<deadline:time.sleep(.01)
            assert sum(j.done() for j in jobs)==13 and measured.peak==2
            release.set();responses=[j.result(timeout=5) for j in jobs]
        assert sorted(r.status_code for r in responses)==[200]*2+[503]*13
        with Session(engine) as db:
            assert len(db.scalars(select(User)).all())==len(db.scalars(select(Profile)).all())==2
            assert sum(i.redeemed_at is not None for i in db.scalars(select(Invite)))==0
        index=next(i for i,r in enumerate(responses) if r.status_code==503)
        assert clients[index].post('/api/auth/register',headers=bootstrap(clients[index]),json={
            'participant_username':'burst-'+str(index),'password':PASSWORD,'initial_profile':PROFILE,'consent_version':'synthetic-test'}).status_code==200
        assert gate.active==0
    finally:
        release.set()
        for client in clients:client.close()


@pytest.mark.parametrize('action',['cancel','timeout'])
def test_abandoned_request_retains_actual_execution_permit(setup,monkeypatch,action):
    c,engine=setup;username=register(c,engine).json()['participant_username']
    header=bootstrap(c);header['Cookie']='healingpath-dev='+c.cookies.get('healingpath-dev')
    gate=passwords.PasswordGate(1);monkeypatch.setattr(passwords,'gate',gate)
    release=threading.Event();measured=MeasuredHasher(passwords.hasher,release)
    monkeypatch.setattr(passwords,'hasher',measured)
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://testserver') as client:
            task=asyncio.create_task(client.post('/api/auth/login',headers=header,
                json={'participant_username':username,'password':PASSWORD}))
            for _ in range(300):
                if measured.entered.is_set():break
                await asyncio.sleep(.01)
            assert measured.entered.is_set()
            assert engine.pool.checkedout()==0  # No connection across computation or capacity wait.
            if action=='timeout':
                with pytest.raises(TimeoutError):await asyncio.wait_for(asyncio.shield(task),.01)
            else:task.cancel()
            await asyncio.sleep(.02)
            assert gate.active==1 and measured.active==1
            with pytest.raises(passwords.PasswordBusy):passwords.verify(passwords.dummy_hash,PASSWORD)
            release.set()
            try:await task
            except asyncio.CancelledError:pass
            for _ in range(300):
                if not gate.active:break
                await asyncio.sleep(.01)
            assert gate.active==0 and measured.active==0
    try:asyncio.run(scenario())
    finally:release.set()
    assert c.post('/api/auth/login',headers=bootstrap(c),json={'participant_username':username,'password':PASSWORD}).status_code==200


def test_real_socket_disconnect_does_not_release_worker_permit(setup,monkeypatch):
    import http.client,json,socket,uvicorn
    c,engine=setup;username=register(c,engine).json()['participant_username']
    headers=bootstrap(c);headers.update(Cookie='healingpath-dev='+c.cookies.get('healingpath-dev'),**{'Content-Type':'application/json'})
    gate=passwords.PasswordGate(1);monkeypatch.setattr(passwords,'gate',gate)
    release=threading.Event();measured=MeasuredHasher(passwords.hasher,release)
    monkeypatch.setattr(passwords,'hasher',measured)
    sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(app,log_level='error',access_log=False,proxy_headers=False))
    worker=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);worker.start()
    connection=http.client.HTTPConnection('127.0.0.1',port,timeout=.05)
    try:
        deadline=time.monotonic()+3
        while not server.started and time.monotonic()<deadline:time.sleep(.01)
        assert server.started
        connection.request('POST','/api/auth/login',json.dumps({'participant_username':username,'password':PASSWORD}),headers)
        assert measured.entered.wait(3)
        with pytest.raises(TimeoutError):connection.getresponse()
        connection.close()  # Actual TCP client disconnect, while native work still runs.
        assert gate.active==1 and engine.pool.checkedout()==0
        r=c.post('/api/auth/login',headers=bootstrap(c),json={'participant_username':username,'password':PASSWORD})
        assert r.status_code==503
        release.set()
        deadline=time.monotonic()+3
        while gate.active and time.monotonic()<deadline:time.sleep(.01)
        assert gate.active==0
        assert c.post('/api/auth/login',headers=bootstrap(c),json={'participant_username':username,'password':PASSWORD}).status_code==200
    finally:
        release.set();connection.close();server.should_exit=True;worker.join(5);sock.close()


def test_registration_and_deletion_are_guarded_without_connections(setup,monkeypatch):
    c,engine=setup;original=passwords.hasher
    seen=[]
    class Inspect:
        def hash(self,*args):seen.append(('hash',engine.pool.checkedout()));return original.hash(*args)
        def verify(self,*args):seen.append(('verify',engine.pool.checkedout()));return original.verify(*args)
    monkeypatch.setattr(passwords,'hasher',Inspect())
    assert register(c,engine).status_code==200
    assert c.request('DELETE','/api/auth/me',headers=bootstrap(c),json={'password':PASSWORD}).status_code==200
    assert seen==[('hash',0),('verify',0)]
