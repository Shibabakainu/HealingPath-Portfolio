"""1/5/10/15 participants, duplicate logical requests, entirely synthetic providers."""
import asyncio,json,statistics,time,threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from test_auth import setup,register,bootstrap
from test_experiences import STATE
from healingpath.api import app
from healingpath.db_models import Experience
from healingpath.text_analysis import get_text_analyzer,zero_steps
from healingpath.route_provider import get_route_provider
from test_journey import FakeRoutes,BODY


class ProviderClock:
    """Per-request-loop test clock, scoped strictly to the real provider guard.

    TestClient's unentered clients create a portal loop for each request. Freeze
    only that loop while synchronizing provider starts, then advance to a known
    mock completion time. Real asyncio.timeout/wait_for still decide/cancel.
    OS scheduling, DB/auth work and duplicate lock waits are not simulated.
    """
    marker='_healingpath_test_provider_clock'
    def __enter__(self):
        self.loop=asyncio.get_running_loop()
        assert not hasattr(self.loop,self.marker),'Overlapping clock scopes on one loop'
        self.original=self.loop.time;self.start=self.original();self.elapsed=0
        self.loop.time=lambda:self.start+self.elapsed
        setattr(self.loop,self.marker,self)
        return self
    def advance(self,seconds):
        assert seconds>=self.elapsed
        self.elapsed=seconds
    def __exit__(self,*error):
        self.loop.time=self.original;delattr(self.loop,self.marker)


async def provider_delay(seconds,cohort):
    loop=asyncio.get_running_loop();clock=getattr(loop,ProviderClock.marker)
    # All requested participants must be in flight before any can finish.
    # The wall-clock watchdog detects a missing participant; it is not a provider
    # deadline and never changes production configuration.
    await asyncio.to_thread(cohort.wait,10)
    loop.call_soon(clock.advance,seconds)
    await asyncio.sleep(seconds)


@pytest.mark.parametrize('seconds,expires',[(.8,False),(1.2,True)])
def test_provider_clock_restores_loop_after_guard(seconds,expires):
    async def check():
        loop=asyncio.get_running_loop();original=loop.time
        async def guarded():
            with ProviderClock() as clock:
                async with asyncio.timeout(1):
                    loop.call_soon(clock.advance,seconds)
                    await asyncio.sleep(seconds)
        if expires:
            with pytest.raises(TimeoutError):await guarded()
        else:await guarded()
        assert loop.time==original and not hasattr(loop,ProviderClock.marker)
    asyncio.run(check())


@pytest.mark.parametrize('users',[1,5,10,15])
@pytest.mark.parametrize('mode',['normal','near_timeout','timeout'])
def test_participant_burst(setup,users,mode,monkeypatch):
    c,e=setup;clients=[TestClient(app) for _ in range(users)];headers=[];keys=[str(uuid4()) for _ in clients]
    for client in clients:
        assert register(client,e).status_code==200;headers.append(bootstrap(client))
    import healingpath.experiences as experiences
    original_resolve=experiences.resolve_analysis
    async def clocked_resolve(*args,**kwargs):
        with ProviderClock():return await original_resolve(*args,**kwargs)
    monkeypatch.setattr(experiences,'resolve_analysis',clocked_resolve)
    cohort=threading.Barrier(users)
    class Analyzer:
        provider,model,timeout_seconds='fake','synthetic-concurrency',1.
        def __init__(self):self.calls=Counter();self.active=0;self.peak=0;self.cancelled=0;self.lock=threading.Lock()
        async def analyze(self,text):
            with self.lock:self.calls[text]+=1;self.active+=1;self.peak=max(self.peak,self.active)
            try:await provider_delay({'normal':.04,'near_timeout':.8,'timeout':1.2}[mode],cohort);return zero_steps()
            except asyncio.CancelledError:
                with self.lock:self.cancelled+=1
                raise
            finally:
                with self.lock:self.active-=1
    a=Analyzer();app.dependency_overrides[get_text_analyzer]=lambda:a
    def attempt(index):
        i=index//2;start=time.perf_counter()
        r=clients[i].post('/api/experiences',headers=headers[i],json=dict(client_request_id=keys[i],current_state=STATE,emotion_text='synthetic-'+str(i)))
        return r,time.perf_counter()-start
    start=time.perf_counter()
    try:
        with ThreadPoolExecutor(users*2) as pool:results=list(pool.map(attempt,range(users*2)))
        responses=[r for r,t in results];latencies=[t for r,t in results]
        with Session(e) as db:rows=db.scalar(select(func.count()).select_from(Experience))
        errors=sum(r.status_code!=200 for r in responses)
        fallbacks=sum(r.json().get('analysis',{}).get('reason_code')=='timeout' for r in responses)
        metrics=dict(users=users,mode=mode,provider_clock='controlled',total_s=round(time.perf_counter()-start,3),median_s=round(statistics.median(latencies),3),max_s=round(max(latencies),3),http_errors=errors,timeout_responses=fallbacks,peak_provider=a.peak,cancelled_providers=a.cancelled,duplicate_experiences=rows-users,duplicate_provider_calls=sum(a.calls.values())-users)
        print('CONCURRENCY '+json.dumps(metrics))
        assert errors==0 and rows==users and sum(a.calls.values())==users
        assert a.peak<=15 and a.active==0
        assert a.peak==users and a.cancelled==(users if mode=='timeout' else 0)
        assert fallbacks==(users*2 if mode=='timeout' else 0)
        assert {r.json()['analysis']['reason_code'] for r in responses}==({'timeout'} if mode=='timeout' else {'zero_steps'})
        for i in range(users):assert responses[i*2].json()==responses[i*2+1].json()
    finally:
        app.dependency_overrides.pop(get_text_analyzer,None)
        for client in clients:client.close()


@pytest.mark.parametrize('users',[1,5,10,15])
@pytest.mark.parametrize('mode',['normal','near_timeout','timeout'])
def test_route_burst(users,mode):
    cohort=threading.Barrier(users)
    class Routes(FakeRoutes):
        def __init__(self):super().__init__();self.active=0;self.peak=0;self.started=0;self.cancelled=0;self.lock=threading.Lock()
        async def route(self,origin,destination):
            with self.lock:self.active+=1;self.started+=1;self.peak=max(self.peak,self.active)
            try:
                await provider_delay({'normal':.04,'near_timeout':.8,'timeout':1.2}[mode],cohort)
                return await super().route(origin,destination)
            except asyncio.CancelledError:
                with self.lock:self.cancelled+=1
                raise
            finally:
                with self.lock:self.active-=1
    provider=Routes()
    async def clocked_provider():
        with ProviderClock():yield provider
    app.dependency_overrides[get_route_provider]=clocked_provider
    def attempt(i):
        start=time.perf_counter()
        with TestClient(app) as c:r=c.post('/api/journey/route',json=BODY)
        return r,time.perf_counter()-start
    start=time.perf_counter()
    try:
        with ThreadPoolExecutor(users) as pool:results=list(pool.map(attempt,range(users)))
        responses=[r for r,t in results];latencies=[t for r,t in results]
        errors=sum(r.status_code!=200 for r in responses)
        timeouts=sum(r.json().get('reason_code')=='timeout' for r in responses)
        print('ROUTE_CONCURRENCY '+json.dumps(dict(users=users,mode=mode,provider_clock='controlled',total_s=round(time.perf_counter()-start,3),median_s=round(statistics.median(latencies),3),max_s=round(max(latencies),3),http_errors=errors,timeout_responses=timeouts,peak_provider=provider.peak,cancelled_providers=provider.cancelled,duplicate_provider_calls=provider.started-users)))
        assert errors==0 and provider.started==users and provider.active==0 and provider.peak<=15
        assert provider.peak==users and provider.cancelled==(users if mode=='timeout' else 0)
        assert timeouts==(users if mode=='timeout' else 0)
        assert {r.json()['status'] for r in responses}==({'fallback'} if mode=='timeout' else {'ok'})
    finally:app.dependency_overrides.pop(get_route_provider,None)
