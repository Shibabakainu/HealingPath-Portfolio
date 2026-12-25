"""No providers or participant databases: replay is owned and read-only."""
from uuid import uuid4
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from test_experiences import participant,create
from test_discovery import service,STATE
from test_auth import setup,register,bootstrap
from healingpath.db_models import Experience
from healingpath.journey import DESTINATIONS


def test_owned_replay_never_reanalyzes_or_creates(participant):
    c,e,analyzer=participant
    first=create(c,emotion_text='synthetic input').json();id=first['experience_id']
    for _ in range(3):
        r=c.get('/api/experiences/'+id+'/recommendations')
        assert r.status_code==200 and r.json()==first
        assert r.headers['cache-control']=='no-store'
    assert analyzer.calls==1
    with Session(e) as db:assert db.scalar(select(func.count()).select_from(Experience))==1
    c.cookies.clear();register(c,e)
    assert c.get('/api/experiences/'+id+'/recommendations').status_code==404


def test_map_reference_projection_and_public_catalog(service):
    c,e,provider=service
    response=c.get('/api/journey/config');assert response.status_code==200
    points=response.json()['detail_destinations']
    assert len(points)==29
    assert set(id for id,p in points.items() if p['kind']=='approved_arrival')==set(id for id,d in DESTINATIONS.items() if d.arrival)
    assert points['tokyo-mount-takao']['kind']=='facility_reference'
    assert 'aina-satoyama-park' not in points
    for p in points.values():
        assert -90<=p['latitude']<=90 and -180<=p['longitude']<=180
        assert p['source'].startswith('https://')
    catalog=c.get('/api/discovery/catalog').json()['spots']
    assert len(catalog)==30 and len({r['spot_id'] for r in catalog})==30
    assert all('match_score' not in r and 'api_key' not in r for r in catalog)
    assert provider.calls==[]


def test_google_times_are_live_only_not_durable_or_requeried(service):
    c,e,provider=service;provider.name='google_transit';register(c,e)
    body=dict(mode='registered',origin_id='osaka-umeda',destination_region='osaka',state=STATE,client_request_id=str(uuid4()))
    first=c.post('/api/experiences/discovery',headers=bootstrap(c),json=body)
    assert first.status_code==200,first.text
    data=first.json();id=data['experience_id']
    assert data['recommendations'][0]['travel_time_min']>0
    saved=c.get('/api/experiences/'+id).json()
    assert all(r['travel_retained'] is False and r['travel_time_min'] is None and r['final_score'] is None for r in saved['top6_snapshot'])
    replay=c.get('/api/experiences/'+id+'/recommendations')
    assert replay.status_code==200 and replay.json()['restored']
    assert replay.json()['recommendations'][0]['travel_time_min'] is None
    assert c.post('/api/experiences/discovery',headers=bootstrap(c),json=body).json()==replay.json()
    assert len(provider.calls)==1


def test_diagnostics_log_counts_and_latency_without_exception_payload(caplog):
    import asyncio
    import logging
    import pytest
    from healingpath.diagnostics import observe,counts
    marker='SYNTHETIC_PRIVATE_DIAGNOSTIC_PAYLOAD'
    @observe('openai')
    async def operation():raise RuntimeError(marker)
    before=counts['openai']
    with caplog.at_level(logging.INFO,logger='uvicorn.error.healingpath.providers'):
        with pytest.raises(RuntimeError):asyncio.run(operation())
    assert counts['openai']==before+1
    assert 'integration=openai status=error elapsed_ms=' in caplog.text
    assert marker not in caplog.text
