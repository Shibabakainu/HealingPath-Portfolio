"""Local capacity probe ONLY; real production app/Argon2, disposable DB required.

Never select this module in a deployment. It adds instrumentation, no provider.
"""
import threading
import os
if (os.getenv('HEALINGPATH_CAPACITY_TEST')!='synthetic-only'
    or any(os.getenv(k) for k in ('OPENAI_API_KEY','GOOGLE_MAPS_ROUTES_API_KEY','GOOGLE_MAPS_BROWSER_API_KEY'))
    or any(os.getenv(k)!='false' for k in ('HEALINGPATH_TEXT_ANALYSIS_ENABLED','HEALINGPATH_ROUTES_ENABLED'))):
    raise RuntimeError('Capacity harness requires explicit synthetic-only, provider-free configuration')
from healingpath import passwords
from healingpath.deployment import app
from healingpath.api import app as api


class CountActualExecutions:
    def __init__(self,original):
        self.original=original;self.lock=threading.Lock();self.active=0;self.peak=0
    def run(self,method,*args):
        with self.lock:self.active+=1;self.peak=max(self.peak,self.active)
        try:return getattr(self.original,method)(*args)
        finally:
            with self.lock:self.active-=1
    def hash(self,*args):return self.run('hash',*args)
    def verify(self,*args):return self.run('verify',*args)


measured=CountActualExecutions(passwords.hasher)
passwords.hasher=measured


@api.get('/api/test-password-capacity')
def capacity():
    return {'active':measured.active,'peak':measured.peak,'gate_peak':passwords.gate.peak}
