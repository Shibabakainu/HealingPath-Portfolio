"""Explicit Render ingress contract. Raw socket peer is retained by Uvicorn."""
import ipaddress
import os
import re
from starlette.responses import JSONResponse


def render_native_host():
    """Opt in to Render's edge AND the operator-controlled workspace boundary.

    Render's public port is not directly internet reachable. Its private network
    includes same-workspace services, which CAN supply arbitrary headers. Host
    validation is not authentication of those callers: all such workloads and
    deployers must be trusted before the operator enables this mode.
    """
    if os.getenv('RENDER')!='true':
        raise ValueError('Render-native mode requires the Render runtime')
    if os.getenv('HEALINGPATH_RENDER_TRUST_WORKSPACE')!='true':
        raise ValueError('Render-native mode requires a trusted private workspace')
    host=os.getenv('RENDER_EXTERNAL_HOSTNAME','')
    if (not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.onrender\.com',host)
        or os.getenv('HEALINGPATH_TRUSTED_ORIGINS')!='https://'+host):
        raise ValueError('Render-native mode requires the exact Render HTTPS origin')
    return host


def proxy_policy():
    mode=os.getenv('HEALINGPATH_PROXY_MODE','render' if os.getenv('RENDER')=='true' else 'direct')
    if os.getenv('RENDER')=='true' and mode not in ('render','render-native'):
        raise ValueError('Render requires an explicit ingress policy')
    if mode=='direct':return mode,()
    if mode=='render-native':
        render_native_host()
        return mode,()
    if mode!='render':raise ValueError('Unknown proxy mode')
    raw=os.getenv('HEALINGPATH_TRUSTED_PROXY_CIDRS','')
    try:
        networks=tuple(ipaddress.ip_network(part.strip(),strict=True) for part in raw.split(','))
        if not networks or any(n.prefixlen==0 for n in networks):raise ValueError()
    except ValueError:raise ValueError('Render requires verified ingress CIDRs, never wildcard/outbound ranges') from None
    return mode,networks


class TrustedIngress:
    def __init__(self,app):
        self.app=app
        self.mode,self.networks=proxy_policy()
        self.host=render_native_host() if self.mode=='render-native' else None

    async def __call__(self,scope,receive,send):
        if scope['type']!='http' or self.mode=='direct':return await self.app(scope,receive,send)
        # Read-only probes can originate from Render's private health checker.
        # They expose neither identity nor any proxy-derived state.
        if scope['method'] in ('GET','HEAD') and scope['path'] in ('/api/health','/api/ready'):
            return await self.app(scope,receive,send)
        if self.mode=='render':
            try:
                peer=ipaddress.ip_address(scope['client'][0])
                if not any(peer in network for network in self.networks):raise ValueError()
            except (ValueError,KeyError,TypeError):
                return await self.reject(scope,receive,send,403)
        headers={}
        for name,value in scope.get('headers',[]):headers.setdefault(name.lower(),[]).append(value)
        if self.mode=='render-native':
            # Reject internal hostnames, duplicate Host and forwarded-host tricks.
            # A trusted private caller can forge Host too; see the opt-in above.
            hosts=headers.get(b'host',[])
            if len(hosts)!=1 or hosts[0].lower()!=self.host.encode('ascii'):
                return await self.reject(scope,receive,send,403)
        try:
            claimed=headers.get(b'cf-connecting-ip',[])
            protocol=headers.get(b'x-forwarded-proto',[])
            if len(claimed)!=1 or protocol!=[b'https']:raise ValueError()
            raw=claimed[0].decode('ascii')
            if raw!=raw.strip() or '%' in raw:raise ValueError()
            client=str(ipaddress.ip_address(raw))  # Reject lists, ports, malformed/duplicate metadata.
        except (ValueError,UnicodeError):
            return await self.reject(scope,receive,send,503)
        # X-Forwarded-For (including its leftmost caller-controlled entry) is unused.
        scope={**scope,'client':(client,0),'scheme':'https'}
        return await self.app(scope,receive,send)

    @staticmethod
    async def reject(scope,receive,send,status):
        return await JSONResponse({'detail':'ingress_unverified'},status_code=status,
            headers={'Cache-Control':'no-store','Retry-After':'1'})(scope,receive,send)


def cors_origins():
    if os.getenv('HEALINGPATH_ENVIRONMENT')=='production':
        from .auth import trusted_origins
        return sorted(o for o in trusted_origins() if o.startswith('https://'))
    return ['http://localhost','http://127.0.0.1','http://localhost:5500','http://127.0.0.1:5500']+[
        o.strip() for o in os.getenv('HEALINGPATH_ALLOWED_ORIGINS','').split(',')
        if o.strip().startswith(('http://','https://')) and '*' not in o]
