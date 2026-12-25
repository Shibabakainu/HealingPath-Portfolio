"""Explicit ingress simulation, not proof of the future live Render header chain."""
import pytest
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse
from fastapi.testclient import TestClient
from healingpath.proxy import TrustedIngress,proxy_policy,cors_origins
from healingpath.security import RequestProtection

HEADERS={'CF-Connecting-IP':'198.51.100.10','X-Forwarded-Proto':'https'}
PEER=('10.20.30.1',1234)


@pytest.fixture
def render(monkeypatch):
    monkeypatch.setenv('HEALINGPATH_PROXY_MODE','render')
    monkeypatch.setenv('HEALINGPATH_TRUSTED_PROXY_CIDRS','10.20.30.0/24,fd00:1234::/64')


async def echo(scope,receive,send):
    if scope['type']=='lifespan':
        while True:
            message=await receive()
            if message['type']=='lifespan.startup':await send({'type':'lifespan.startup.complete'})
            else:
                await send({'type':'lifespan.shutdown.complete'});return
    await JSONResponse({'client':scope['client'][0],'scheme':scope['scheme']})(scope,receive,send)


@pytest.mark.parametrize('path,category',[('/api/auth/login','LOGIN'),('/api/discovery','PUBLIC_DISCOVERY'),
    ('/api/recommendations','PUBLIC_TEXT'),('/api/journey/route','PUBLIC_ROUTES')])
def test_two_participants_and_spoofed_xff_have_independent_limits(render,monkeypatch,path,category):
    monkeypatch.setenv('HEALINGPATH_RATE_'+category,'1')
    with TestClient(TrustedIngress(RequestProtection(echo)),client=PEER) as c:
        first=c.post(path,headers=HEADERS,json={})
        assert first.json()=={'client':'198.51.100.10','scheme':'https'}
        second=c.post(path,headers={**HEADERS,'CF-Connecting-IP':'198.51.100.11',
            'X-Forwarded-For':'203.0.113.99, 192.0.2.4, 10.20.30.1'},json={})
        assert second.status_code==200 and second.json()['client']=='198.51.100.11'
        assert c.post(path,headers={**HEADERS,'X-Forwarded-For':'203.0.113.200'},json={}).status_code==429
        assert c.post(path,headers={**HEADERS,'CF-Connecting-IP':'198.51.100.11'},json={}).status_code==429


@pytest.mark.parametrize('headers',[{}, {'X-Forwarded-For':'198.51.100.10','X-Forwarded-Proto':'https'},
    {**HEADERS,'CF-Connecting-IP':'198.51.100.10, 198.51.100.11'},
    {**HEADERS,'CF-Connecting-IP':'198.51.100.10:443'},
    {**HEADERS,'CF-Connecting-IP':'fe80::1%eth0'},
    {**HEADERS,'X-Forwarded-Proto':'http'}, {**HEADERS,'X-Forwarded-Proto':'https,http'},
    [('CF-Connecting-IP','198.51.100.10'),('CF-Connecting-IP','198.51.100.11'),('X-Forwarded-Proto','https')]])
def test_ambiguous_missing_or_bad_metadata_fails_closed(render,headers):
    with TestClient(TrustedIngress(echo),client=PEER) as c:
        r=c.post('/api/auth/login',headers=headers,json={})
        assert r.status_code==503 and r.json()=={'detail':'ingress_unverified'}
        assert r.headers['cache-control']=='no-store'


def test_untrusted_direct_peer_cannot_claim_headers(render):
    with TestClient(TrustedIngress(echo),client=('192.0.2.4',123)) as c:
        assert c.post('/api/auth/login',headers=HEADERS,json={}).status_code==403


def test_ipv6_and_probe_exemption(render):
    with TestClient(TrustedIngress(echo),client=('fd00:1234::1',123)) as c:
        r=c.get('/',headers={**HEADERS,'CF-Connecting-IP':'2001:db8::1234'})
        assert r.json()=={'client':'2001:db8::1234','scheme':'https'}
    with TestClient(TrustedIngress(echo),client=('192.0.2.4',123)) as c:
        assert c.get('/api/health').status_code==c.get('/api/ready').status_code==200
        assert c.post('/api/ready',headers=HEADERS).status_code==403
        assert c.get('/api/profile').status_code==403


def test_local_development_ignores_proxy_claims(monkeypatch):
    monkeypatch.delenv('HEALINGPATH_PROXY_MODE',raising=False)
    with TestClient(TrustedIngress(echo),client=('127.0.0.1',123)) as c:
        assert c.post('/api/auth/login',headers=HEADERS).json()=={'client':'127.0.0.1','scheme':'http'}


def test_render_cannot_silently_use_direct_mode(monkeypatch):
    monkeypatch.setenv('RENDER','true')
    monkeypatch.setenv('HEALINGPATH_PROXY_MODE','direct')
    with pytest.raises(ValueError):proxy_policy()
    monkeypatch.delenv('HEALINGPATH_PROXY_MODE')
    monkeypatch.delenv('HEALINGPATH_TRUSTED_PROXY_CIDRS',raising=False)
    with pytest.raises(ValueError):proxy_policy()


@pytest.mark.parametrize('cidrs',['','*','0.0.0.0/0','::/0','not-a-network','10.2.3.4/24'])
def test_unsafe_ingress_configuration_refused(render,monkeypatch,cidrs):
    monkeypatch.setenv('HEALINGPATH_TRUSTED_PROXY_CIDRS',cidrs)
    with pytest.raises(ValueError):proxy_policy()


def test_production_cors_excludes_development_origins(monkeypatch):
    monkeypatch.setenv('HEALINGPATH_ENVIRONMENT','production')
    monkeypatch.setenv('HEALINGPATH_TRUSTED_ORIGINS','https://study.invalid')
    monkeypatch.setenv('HEALINGPATH_ALLOWED_ORIGINS','http://localhost:5500,https://evil.invalid')
    app=FastAPI();app.add_middleware(CORSMiddleware,allow_origins=cors_origins(),allow_credentials=True,allow_methods=['POST'])
    with TestClient(app) as c:
        assert c.options('/',headers={'Origin':'https://study.invalid','Access-Control-Request-Method':'POST'}).status_code==200
        for origin in ('http://localhost:5500','https://evil.invalid'):
            assert c.options('/',headers={'Origin':origin,'Access-Control-Request-Method':'POST'}).status_code==400


from test_auth import setup,register,bootstrap
from healingpath.api import app as business_api


def test_verified_ingress_preserves_registered_origin_csrf(setup,render):
    _,engine=setup
    with TestClient(TrustedIngress(business_api),client=PEER) as c:
        # Helpers' default bootstrap must carry the same trusted ingress headers.
        c.headers.update(HEADERS)
        assert register(c,engine).status_code==200
        assert c.get('/api/profile').status_code==200
        assert c.post('/api/auth/logout',headers={**bootstrap(c),'Origin':'https://untrusted.invalid'}).status_code==403
        assert c.post('/api/auth/logout',headers=bootstrap(c)).status_code==200


NATIVE_HOST='healing-path.onrender.com'
NATIVE_ORIGIN='https://'+NATIVE_HOST


@pytest.fixture
def native(monkeypatch):
    monkeypatch.setenv('RENDER','true')
    monkeypatch.setenv('HEALINGPATH_PROXY_MODE','render-native')
    monkeypatch.setenv('HEALINGPATH_RENDER_TRUST_WORKSPACE','true')
    monkeypatch.setenv('RENDER_EXTERNAL_HOSTNAME',NATIVE_HOST)
    monkeypatch.setenv('HEALINGPATH_TRUSTED_ORIGINS',NATIVE_ORIGIN)
    monkeypatch.delenv('HEALINGPATH_TRUSTED_PROXY_CIDRS',raising=False)


@pytest.mark.parametrize('name,value',[
    ('RENDER',None),('RENDER','false'),
    ('HEALINGPATH_RENDER_TRUST_WORKSPACE',None),
    ('HEALINGPATH_RENDER_TRUST_WORKSPACE','false'),
    ('RENDER_EXTERNAL_HOSTNAME','localhost'),
    ('RENDER_EXTERNAL_HOSTNAME','evil.invalid'),
    ('RENDER_EXTERNAL_HOSTNAME','healing-path.onrender.com/path'),
    ('HEALINGPATH_TRUSTED_ORIGINS','http://'+NATIVE_HOST),
    ('HEALINGPATH_TRUSTED_ORIGINS',NATIVE_ORIGIN+'/'),
    ('HEALINGPATH_TRUSTED_ORIGINS','https://evil.invalid'),
])
def test_native_requires_platform_exact_origin_and_workspace_opt_in(native,monkeypatch,name,value):
    if value is None:monkeypatch.delenv(name,raising=False)
    else:monkeypatch.setenv(name,value)
    with pytest.raises(ValueError):TrustedIngress(echo)


def test_native_never_becomes_the_implicit_render_default(native,monkeypatch):
    monkeypatch.delenv('HEALINGPATH_PROXY_MODE')
    with pytest.raises(ValueError):proxy_policy()  # Legacy CIDR policy still fails closed.


@pytest.mark.parametrize('host',['internal-service:10000','evil.invalid',NATIVE_HOST+':444'])
def test_native_rejects_internal_or_wrong_host_despite_forwarded_claims(native,host):
    with TestClient(TrustedIngress(echo),base_url=NATIVE_ORIGIN,client=PEER) as c:
        r=c.get('/api/profile',headers={**HEADERS,'Host':host,
            'X-Forwarded-Host':NATIVE_HOST,'Forwarded':'host='+NATIVE_HOST+';proto=https'})
        assert r.status_code==403 and r.json()=={'detail':'ingress_unverified'}


def test_native_rejects_duplicate_host(native):
    with TestClient(TrustedIngress(echo),base_url=NATIVE_ORIGIN,client=PEER) as c:
        assert c.get('/',headers=[*HEADERS.items(),('Host',NATIVE_HOST),
            ('Host','internal.invalid')]).status_code==403


@pytest.mark.parametrize('metadata',[{},
    {'X-Forwarded-For':'198.51.100.10','X-Forwarded-Proto':'https'},
    {**HEADERS,'CF-Connecting-IP':'198.51.100.10, 198.51.100.11'},
    {**HEADERS,'CF-Connecting-IP':'not-an-ip'},
    {**HEADERS,'CF-Connecting-IP':'198.51.100.10:443'},
    {**HEADERS,'CF-Connecting-IP':'fe80::1%eth0'},
    {**HEADERS,'X-Forwarded-Proto':'http'},
    [('CF-Connecting-IP','198.51.100.10'),('CF-Connecting-IP','198.51.100.11'),
     ('X-Forwarded-Proto','https')],
    [('CF-Connecting-IP','198.51.100.10'),('X-Forwarded-Proto','https'),
     ('X-Forwarded-Proto','https')],
])
def test_native_bad_or_duplicate_metadata_fails_closed(native,metadata):
    with TestClient(TrustedIngress(echo),base_url=NATIVE_ORIGIN,client=PEER) as c:
        r=c.post('/api/auth/login',headers=metadata,json={})
        assert r.status_code==503 and r.json()=={'detail':'ingress_unverified'}
        assert r.headers['cache-control']=='no-store'


def test_native_xff_cannot_evade_limits_and_clients_have_separate_buckets(native,monkeypatch):
    monkeypatch.setenv('HEALINGPATH_RATE_LOGIN','1')
    with TestClient(TrustedIngress(RequestProtection(echo)),base_url=NATIVE_ORIGIN,client=PEER) as c:
        assert c.post('/api/auth/login',headers=HEADERS,json={}).json()=={
            'client':'198.51.100.10','scheme':'https'}
        assert c.post('/api/auth/login',headers={**HEADERS,
            'X-Forwarded-For':'203.0.113.9','X-Real-IP':'203.0.113.8'},json={}).status_code==429
        assert c.post('/api/auth/login',headers={**HEADERS,
            'CF-Connecting-IP':'198.51.100.11'},json={}).status_code==200


def test_native_private_caller_with_forged_canonical_headers_is_inside_trust_boundary(native):
    # Deliberately documents the limitation: Host is not peer authentication.
    # Untrusted same-workspace workloads MUST prevent enabling this mode.
    with TestClient(TrustedIngress(echo),base_url=NATIVE_ORIGIN,client=PEER) as c:
        assert c.get('/',headers=HEADERS).status_code==200


def test_native_preserves_secure_cookie_csrf_authentication_and_owner_isolation(setup,native,monkeypatch):
    from test_auth import invite,PASSWORD,PROFILE
    _,engine=setup
    monkeypatch.setenv('HEALINGPATH_COOKIE_SECURE','true')
    def register_native(c):
        csrf=c.get('/api/auth/csrf').json()['csrf_token']
        response=c.post('/api/auth/register',headers={'Origin':NATIVE_ORIGIN,'X-CSRF-Token':csrf},
            json=dict(participant_username="native-"+__import__("secrets").token_hex(8),password=PASSWORD,
                initial_profile=PROFILE,consent_version='synthetic-test-only'))
        assert response.status_code==200
        cookie=response.headers['set-cookie'].lower()
        assert '__host-healingpath=' in cookie and 'secure' in cookie
        assert 'httponly' in cookie and 'samesite=lax' in cookie
    with TestClient(TrustedIngress(business_api),base_url=NATIVE_ORIGIN,client=PEER) as a:
        a.headers.update(HEADERS)
        assert a.get('/api/profile').status_code==401
        register_native(a)
        token=a.get('/api/auth/csrf').json()['csrf_token']
        headers={'Origin':NATIVE_ORIGIN,'X-CSRF-Token':token}
        assert a.post('/api/auth/logout',headers={**headers,'Origin':'https://evil.invalid'}).status_code==403
        assert a.post('/api/auth/logout',headers={**headers,'X-CSRF-Token':'wrong'}).status_code==403
        import uuid
        created=a.post('/api/experiences',headers=headers,json=dict(client_request_id=str(uuid.uuid4()),
            current_state=dict(stress_level=7,cognitive_fatigue=6,social_need=0)))
        assert created.status_code==200
        experience_id=created.json()['experience_id']
        with TestClient(TrustedIngress(business_api),base_url=NATIVE_ORIGIN,client=PEER) as b:
            b.headers.update({**HEADERS,'CF-Connecting-IP':'198.51.100.11'})
            register_native(b)
            assert b.get('/api/experiences/'+experience_id).status_code==404
        assert a.get('/api/experiences/'+experience_id).status_code==200
        assert a.post('/api/auth/logout',headers=headers).status_code==200
        assert a.get('/api/profile').status_code==401
