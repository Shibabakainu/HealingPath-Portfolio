"""Single-process admission limits; no request/IP history or external dependencies.

Run ONE API worker. Multiple workers/hosts need shared deployment-layer limits.
Keys are salted process-local digests, expire at the next fixed window and never
leave memory. Forwarded headers and client-supplied usernames are not identities.
"""
import hashlib
import asyncio
import math
import os
import secrets
import threading
import time
from contextlib import asynccontextmanager
from fastapi import Depends, Request
from fastapi.responses import JSONResponse
from .route_provider import get_route_provider


DEFAULTS=dict(LOGIN=60,REGISTER=30,CSRF=600,PUBLIC_TEXT=120,PUBLIC_ROUTES=180,PUBLIC_DISCOVERY=30,TOTAL_DISCOVERY=30,
    USER_TEXT=30,USER_ROUTES=30,TOTAL_TEXT=120,TOTAL_ROUTES=180)


def positive(name,default,maximum=100000):
    try:
        value=int(os.getenv(name,str(default)))
        if not 1<=value<=maximum:raise ValueError
        return value
    except ValueError:return default  # Invalid configuration cannot disable protection.


class Admission:
    def __init__(self):
        self.lock=threading.Lock();self.salt=secrets.token_bytes(32)
        self.counts={};self.window=None;self.active={'text':0,'routes':0,'experiences':0}

    def rate(self,items):
        seconds=positive('HEALINGPATH_RATE_WINDOW_SECONDS',60,3600)
        now=time.monotonic();window=math.floor(now/seconds)
        with self.lock:
            if self.window!=window:self.counts.clear();self.window=window
            keys=[(kind,hashlib.sha256(self.salt+str(actor).encode()).digest()) for kind,actor in items]
            if len(self.counts)+sum(k not in self.counts for k in keys)>10000:
                return max(1,math.ceil(seconds-now%seconds))
            if any(self.counts.get(k,0)>=positive('HEALINGPATH_RATE_'+k[0],DEFAULTS[k[0]]) for k in keys):
                return max(1,math.ceil(seconds-now%seconds))
            for key in keys:self.counts[key]=self.counts.get(key,0)+1
        return None

    def enter(self,kind):
        with self.lock:
            if self.active[kind]>=positive('HEALINGPATH_'+kind.upper()+'_CONCURRENCY',30 if kind=='experiences' else 15,100):return False
            self.active[kind]+=1;return True

    def leave(self,kind):
        with self.lock:self.active[kind]-=1

    def reset(self):
        # Explicit test isolation only; never called by an HTTP endpoint.
        with self.lock:self.counts.clear();self.window=None


admission=Admission()


def rejected(detail='rate_limited',retry=1):
    return JSONResponse({'detail':detail},status_code=429,
        headers={'Cache-Control':'no-store','Retry-After':str(retry)})


@asynccontextmanager
async def inflight(kind):
    if not admission.enter(kind):
        from fastapi import HTTPException
        raise HTTPException(429,'provider_busy',headers={'Cache-Control':'no-store','Retry-After':'1'})
    try:yield
    finally:admission.leave(kind)


@asynccontextmanager
async def provider_budget(kind,request,identity=None):
    # Identity here is obtained from validated backend authentication, never JSON.
    items=[('TOTAL_'+kind.upper(),'process')]
    if identity is not None:items.append(('USER_'+kind.upper(),identity))
    retry=admission.rate(items)
    if retry:
        from fastapi import HTTPException
        raise HTTPException(429,'rate_limited',headers={'Cache-Control':'no-store','Retry-After':str(retry)})
    async with inflight(kind):yield


@asynccontextmanager
async def route_budget(request,provider,spot_id,identity=None):
    from .journey import DESTINATIONS
    destination=DESTINATIONS.get(spot_id) if isinstance(spot_id,str) else None
    if provider.enabled and destination is not None and destination.arrival is not None:
        async with provider_budget('routes',request,identity):yield
    else:yield


async def public_route_budget(request:Request,provider=Depends(get_route_provider)):
    if request.method=='POST' and request.url.path=='/api/journey/route':
        body=await request.json()
        async with route_budget(request,provider,body.get('spot_id') if isinstance(body,dict) else None):yield
    else:yield


class RequestProtection:
    """Bound raw bodies BEFORE JSON parsing/auth/hash/provider work; IP rate ceiling."""
    def __init__(self,app):self.app=app

    async def __call__(self,scope,receive,send):
        if scope['type']!='http' or not scope['path'].startswith('/api/'):
            return await self.app(scope,receive,send)
        path,method=scope['path'],scope['method']
        if method=='OPTIONS':return await self.app(scope,receive,send)
        category=None
        if path=='/api/auth/csrf' and method=='GET':category='CSRF'
        elif path=='/api/auth/login' and method=='POST':category='LOGIN'
        elif path=='/api/auth/register' and method=='POST':category='REGISTER'
        elif path in ('/api/discovery','/api/experiences/discovery') and method=='POST':category='PUBLIC_DISCOVERY'
        elif method=='POST' and path in ('/api/recommendations','/api/experiences'):category='PUBLIC_TEXT'
        elif method=='POST' and (path=='/api/journey/route' or path.startswith('/api/experiences/') and path.endswith('/journey')):category='PUBLIC_ROUTES'
        if category:
            retry=admission.rate([(category,(scope.get('client') or ('unknown',))[0])])
            if retry:return await rejected(retry=retry)(scope,receive,send)
        if method not in ('POST','PUT','PATCH','DELETE'):return await self.app(scope,receive,send)
        limit=positive('HEALINGPATH_MAX_BODY_BYTES',16384,1048576)
        if category=='PUBLIC_ROUTES':limit=min(limit,4096)
        body=bytearray()
        deadline=time.monotonic()+positive('HEALINGPATH_BODY_TIMEOUT_SECONDS',5,10)
        while True:
            try:message=await asyncio.wait_for(receive(),max(.001,deadline-time.monotonic()))
            except TimeoutError:
                return await JSONResponse({'detail':'request_body_timeout'},status_code=408,
                    headers={'Cache-Control':'no-store'})(scope,receive,send)
            if message['type']=='http.disconnect':return
            chunk=message.get('body',b'')
            if len(body)+len(chunk)>limit:
                return await JSONResponse({'detail':'request_too_large'},status_code=413,
                    headers={'Cache-Control':'no-store'})(scope,receive,send)
            body.extend(chunk)
            if not message.get('more_body'):break
        consumed=False
        async def bounded_receive():
            nonlocal consumed
            if not consumed:
                consumed=True;return {'type':'http.request','body':bytes(body),'more_body':False}
            return await receive()
        await self.app(scope,bounded_receive,send)
