"""Loopback-only, synthetic verification process; never a deployment entry point."""
import os
import threading
if (os.getenv('HEALINGPATH_CAPACITY_TEST')!='synthetic-only'
    or any(os.getenv(k) for k in ('OPENAI_API_KEY','GOOGLE_MAPS_ROUTES_API_KEY','GOOGLE_MAPS_BROWSER_API_KEY'))
    or any(os.getenv(k)!='false' for k in ('HEALINGPATH_TEXT_ANALYSIS_ENABLED','HEALINGPATH_ROUTES_ENABLED'))):
    raise RuntimeError('Synthetic verification configuration required')
from healingpath import passwords
from healingpath.api import app as api
from healingpath.deployment import app
from healingpath.text_analysis import get_text_analyzer,zero_steps
from healingpath.travel_provider import get_travel_provider,TransitEstimate,TransitMatrix


class Measured:
    def __init__(self,original):
        self.original=original;self.lock=threading.Lock();self.active=0;self.peak=0
    def call(self,method,*args):
        with self.lock:self.active+=1;self.peak=max(self.peak,self.active)
        try:return getattr(self.original,method)(*args)
        finally:
            with self.lock:self.active-=1
    def hash(self,*args):return self.call('hash',*args)
    def verify(self,*args):return self.call('verify',*args)


class Analyzer:
    provider,model,timeout_seconds='fake','offline-capacity',1
    calls=0
    async def analyze(self,text):self.calls+=1;return zero_steps()


class Transit:
    name,enabled,timeout_seconds='fake',True,1
    calls=0
    async def durations(self,origin,destinations):
        self.calls+=1
        return TransitMatrix({d.spot_id:TransitEstimate(600+i*60,1000) for i,d in enumerate(destinations)}, {},'2026-11-10T00:00:00Z')


measured=Measured(passwords.hasher);passwords.hasher=measured
analyzer=Analyzer();transit=Transit()
api.dependency_overrides[get_text_analyzer]=lambda:analyzer
api.dependency_overrides[get_travel_provider]=lambda:transit


@api.get('/api/verification/capacity')
def capacity():
    # Numeric counters only. No IP, headers, settings, token, username or DB output.
    return {'active':measured.active,'peak':measured.peak,'text_calls':analyzer.calls,'matrix_calls':transit.calls}
