"""Synthetic admission, HTTP static policy and provider rejection tests."""
import asyncio
import threading
import http.client
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient
from healingpath.api import app
from healingpath.security import Admission,admission,RequestProtection
from healingpath.text_analysis import get_text_analyzer,zero_steps
from healingpath.route_provider import get_route_provider
from test_api import VALID_REQUEST
from test_auth import setup,register,bootstrap
from test_experiences import participant,create
from test_journey import setup_route,BODY,FakeRoutes


@pytest.mark.parametrize('path,method,category,body',[
    ('/api/auth/csrf','GET','CSRF',None),('/api/auth/login','POST','LOGIN',{}),
    ('/api/auth/register','POST','REGISTER',{}),('/api/recommendations','POST','PUBLIC_TEXT',{}),
    ('/api/experiences','POST','PUBLIC_TEXT',{}),('/api/journey/route','POST','PUBLIC_ROUTES',{}),
    ('/api/experiences/discovery','POST','PUBLIC_DISCOVERY',{}),
    ('/api/experiences/not-an-id/journey','POST','PUBLIC_ROUTES',{})])
def test_rate_limits_peer_not_user_headers(setup,monkeypatch,path,method,category,body):
    monkeypatch.setenv('HEALINGPATH_RATE_'+category,'1')
    c,e=setup
    with TestClient(app) as c:
        first=c.request(method,path,json=body)
        second=c.request(method,path,json=body,headers={'X-Forwarded-For':'192.0.2.123','X-Real-IP':'192.0.2.124'})
    assert first.status_code!=429 and second.status_code==429
    assert second.headers['retry-after'] and second.headers['cache-control']=='no-store'


@pytest.mark.parametrize('path,limit',[('/api/recommendations',16384),('/api/experiences',16384),
    ('/api/experiences/discovery',16384),
    ('/api/auth/login',16384),('/api/auth/register',16384),('/api/profile',16384),
    ('/api/journey/route',4096),('/api/experiences/synthetic/journey',4096)])
def test_raw_size_before_parsing_auth_provider(path,limit):
    with TestClient(app) as c:
        r=c.request('PUT' if path=='/api/profile' else 'POST',path,content=b'x'*(limit+1))
    assert r.status_code==413 and r.json()=={'detail':'request_too_large'} and r.headers['cache-control']=='no-store'


def test_limits_configuration_and_window_expiry(monkeypatch):
    clock=[1.]
    monkeypatch.setattr('healingpath.security.time.monotonic',lambda:clock[0])
    monkeypatch.setenv('HEALINGPATH_RATE_LOGIN','1');a=Admission()
    assert a.rate([('LOGIN','peer-a')]) is None
    assert a.rate([('LOGIN','peer-a')])>0
    assert a.rate([('LOGIN','peer-b')]) is None
    assert all('peer' not in str(key) for key in a.counts)
    clock[0]=61
    assert a.rate([('LOGIN','peer-a')]) is None
    monkeypatch.setenv('HEALINGPATH_RATE_LOGIN','0')
    for _ in range(59):assert a.rate([('LOGIN','peer-a')]) is None
    assert a.rate([('LOGIN','peer-a')]) is not None


def test_cors_on_rejections_and_normal_inputs(monkeypatch):
    monkeypatch.setenv('HEALINGPATH_RATE_PUBLIC_TEXT','1')
    with TestClient(app) as c:
        assert c.post('/api/recommendations',json=VALID_REQUEST).status_code==200
        r=c.post('/api/recommendations',json=VALID_REQUEST,headers={'Origin':'http://127.0.0.1:5500'})
        assert r.status_code==429 and r.headers['access-control-allow-origin']=='http://127.0.0.1:5500'
        assert c.options('/api/recommendations',headers={'Origin':'https://untrusted.test','Access-Control-Request-Method':'POST'}).status_code==400


def test_text_rate_rejects_before_analyzer(monkeypatch):
    class Analyzer:
        provider,model,timeout_seconds='fake','synthetic',1
        calls=0
        async def analyze(self,text):self.calls+=1;return zero_steps()
    a=Analyzer();app.dependency_overrides[get_text_analyzer]=lambda:a
    monkeypatch.setenv('HEALINGPATH_RATE_TOTAL_TEXT','1')
    try:
        with TestClient(app) as c:
            body={**VALID_REQUEST,'emotion_text':'synthetic'}
            assert c.post('/api/recommendations',json=body).status_code==200
            assert c.post('/api/recommendations',json=body).status_code==429
            assert c.post('/api/recommendations',content='x'*16385).status_code==413
        assert a.calls==1
    finally:app.dependency_overrides.pop(get_text_analyzer,None)


def test_route_rate_rejects_before_provider_but_fallback_remains(setup_route,monkeypatch):
    c,fake=setup_route;monkeypatch.setenv('HEALINGPATH_RATE_TOTAL_ROUTES','1')
    assert c.post('/api/journey/route',json=BODY).status_code==200
    assert c.post('/api/journey/route',json=BODY).status_code==429
    assert len(fake.calls)==1
    assert c.post('/api/journey/route',json={**BODY,'spot_id':'maiko-park'}).json()['status']=='fallback'
    assert len(fake.calls)==1


@pytest.mark.parametrize('value',[[],{},None,True])
def test_bad_route_identity_remains_validation_error(setup_route,value):
    c,fake=setup_route
    assert c.post('/api/journey/route',json={**BODY,'spot_id':value}).status_code==422
    assert fake.calls==[]


def test_user_rate_uses_authenticated_owner_and_retry_is_canonical(participant,monkeypatch):
    from uuid import uuid4
    c,e,a=participant;monkeypatch.setenv('HEALINGPATH_RATE_USER_TEXT','1')
    key=str(uuid4());r=create(c,client_request_id=key,emotion_text='synthetic')
    assert r.status_code==200
    assert create(c,client_request_id=key,emotion_text='synthetic').json()==r.json()
    assert create(c,emotion_text='synthetic').status_code==429
    assert a.calls==1
    other=TestClient(app)
    try:
        register(other,e)
        assert create(other,emotion_text='synthetic').status_code==200
    finally:other.close()


def test_creation_admission_bounds_lock_waiters(participant,monkeypatch):
    c,e,a=participant;monkeypatch.setenv('HEALINGPATH_EXPERIENCES_CONCURRENCY','1')
    assert admission.enter('experiences')
    try:assert create(c,emotion_text='synthetic').status_code==429 and a.calls==0
    finally:admission.leave('experiences')
    assert create(c,emotion_text='synthetic').status_code==200 and a.calls==1


@pytest.mark.parametrize('kind',['text','routes'])
def test_concurrency_no_queue_and_release(kind,monkeypatch):
    from healingpath.security import provider_budget
    monkeypatch.setenv('HEALINGPATH_'+kind.upper()+'_CONCURRENCY','1')
    async def run():
        async with provider_budget(kind,None):
            with pytest.raises(Exception) as caught:
                async with provider_budget(kind,None):raise AssertionError('admitted overload')
            assert caught.value.status_code==429
        assert admission.active[kind]==0
        with pytest.raises(RuntimeError):
            async with provider_budget(kind,None):raise RuntimeError('synthetic')
        assert admission.active[kind]==0
    asyncio.run(run())


def test_text_overload_http_does_not_invoke_second_provider(monkeypatch):
    entered=threading.Event();release=threading.Event()
    class Analyzer:
        provider,model,timeout_seconds='fake','synthetic',2
        calls=0
        async def analyze(self,text):
            self.calls+=1;entered.set()
            while not release.is_set():await asyncio.sleep(.005)
            return zero_steps()
    a=Analyzer();app.dependency_overrides[get_text_analyzer]=lambda:a
    monkeypatch.setenv('HEALINGPATH_TEXT_CONCURRENCY','1')
    def call():
        with TestClient(app) as c:return c.post('/api/recommendations',json={**VALID_REQUEST,'emotion_text':'synthetic'})
    try:
        with ThreadPoolExecutor(1) as pool:
            first=pool.submit(call);assert entered.wait(2)
            try:assert call().status_code==429 and a.calls==1
            finally:release.set()
            assert first.result().status_code==200
        assert admission.active['text']==0
    finally:app.dependency_overrides.pop(get_text_analyzer,None)


def test_stream_size_and_disconnect():
    called=[]
    async def next_app(*args):called.append(1)
    async def run(messages):
        sent=[]
        async def receive():return messages.pop(0)
        async def send(message):sent.append(message)
        await RequestProtection(next_app)({'type':'http','path':'/api/recommendations','method':'POST','client':('test',1)},receive,send)
        return sent
    result=asyncio.run(run([{'type':'http.request','body':b'x'*9000,'more_body':True},{'type':'http.request','body':b'x'*9000}]))
    assert result[0]['status']==413 and not called
    assert asyncio.run(run([{'type':'http.disconnect'}]))==[] and not called


def test_total_body_read_timeout(monkeypatch):
    from healingpath.security import positive
    monkeypatch.setattr('healingpath.security.positive',lambda name,default,maximum=100000:1 if name=='HEALINGPATH_BODY_TIMEOUT_SECONDS' else positive(name,default,maximum))
    async def next_app(*args):raise AssertionError('slow body admitted')
    async def run():
        sent=[]
        async def receive():
            await asyncio.sleep(.8)
            return {'type':'http.request','body':b'x','more_body':True}
        async def send(message):sent.append(message)
        await RequestProtection(next_app)({'type':'http','path':'/api/profile','method':'PUT'},receive,send)
        return sent
    assert asyncio.run(run())[0]['status']==408


def test_route_overload_http_no_provider_call(setup_route,monkeypatch):
    c,fake=setup_route;monkeypatch.setenv('HEALINGPATH_ROUTES_CONCURRENCY','1')
    assert admission.enter('routes')
    try:assert c.post('/api/journey/route',json=BODY).status_code==429 and fake.calls==[]
    finally:admission.leave('routes')
    assert c.post('/api/journey/route',json=BODY).status_code==200


def test_bounded_key_map_and_no_raw_telemetry():
    a=Admission();a.counts={('LOGIN',str(i).encode()):0 for i in range(10000)}
    # Match the current fixed window without clearing this synthetic full map.
    import time
    a.window=int(time.monotonic()//60)
    assert a.rate([('LOGIN','synthetic-peer')]) is not None
    assert len(a.counts)==10000 and not hasattr(a,'requests')


def test_restricted_http_paths_and_asset_graph():
    from http.server import ThreadingHTTPServer
    from scripts.serve_frontend import PublicHandler,PUBLIC
    server=ThreadingHTTPServer(('127.0.0.1',0),PublicHandler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    private=['/requirements.txt','/docs/phase_4_6c2_personalization_ui.md','/healingpath/auth.py',
        '/migrations/env.py','/.git/config','/tests/test_auth.py','/assets/../requirements.txt',
        '/assets/%2e%2e/requirements.txt','/assets/%252e%252e/requirements.txt','/assets%5c..%5crequirements.txt',
        '/assets/..%2f..%2f.git/config','/assets/.env','/assets/synthetic.py']
    try:
        for path in ['/'+p for p in sorted(PUBLIC)]+['/assets/spots/placeholder.svg']+private:
            c=http.client.HTTPConnection('127.0.0.1',server.server_port);c.request('GET',path);r=c.getresponse()
            assert r.status==(404 if path in private else 200),(path,r.status)
            r.read();c.close()
    finally:server.shutdown();server.server_close();thread.join()
