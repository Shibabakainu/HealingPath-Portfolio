"""Temporary staging-only deny-all observer. Never a participant application.

No IP/header/environment is returned over HTTP. Only known synthetic probe paths
are recorded, to one bounded private file. No account/database/provider imports.
"""
import hashlib
import hmac
import ipaddress
import json
import os
from pathlib import Path
import secrets
import threading
from starlette.responses import JSONResponse

TAGS={'/probe/a','/probe/b','/probe/forged-cf','/probe/forged-xff','/probe/missing'}


def observer(output):
    salt=secrets.token_bytes(32);lock=threading.Lock();count=0
    # Exclusive private file: do not overwrite any earlier operator evidence.
    with output.open('x') as file:os.chmod(output,0o600)
    async def app(scope,receive,send):
        nonlocal count
        if scope['type']=='lifespan':
            while True:
                message=await receive()
                if message['type']=='lifespan.startup':await send({'type':'lifespan.startup.complete'})
                else:await send({'type':'lifespan.shutdown.complete'});return
        if scope['path'] in TAGS:
            headers={}
            for name,value in scope.get('headers',[]):headers.setdefault(name.lower(),[]).append(value)
            values=headers.get(b'cf-connecting-ip',[])
            try:peer=str(ipaddress.ip_address(scope['client'][0]))
            except (ValueError,KeyError,TypeError):peer=None
            record={'tag':scope['path'],'socket_peer':peer,'cf_count':len(values),
                'client_hash':hmac.new(salt,values[0],hashlib.sha256).hexdigest() if len(values)==1 else None,
                'forwarded_https':headers.get(b'x-forwarded-proto')==[b'https']}
            with lock:
                if count<32:
                    with output.open('a') as file:file.write(json.dumps(record)+'\n')
                    count+=1
        health=scope['path']=='/api/health' and scope['method'] in ('GET','HEAD')
        await JSONResponse({'status':'ok'} if health else {'detail':'staging_closed'},
            status_code=200 if health else 403,headers={'Cache-Control':'no-store'})(scope,receive,send)
    return app


def make_app():
    if os.getenv('HEALINGPATH_INGRESS_PROBE')!='synthetic-staging-only':
        raise ValueError('Explicit researcher-approved staging probe required')
    folder=Path('/var/data/verification');os.umask(0o077)
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    if folder.is_symlink() or folder.stat().st_mode & 0o077:raise ValueError('Private observation folder required')
    return observer(folder/'ingress-observation.jsonl')
