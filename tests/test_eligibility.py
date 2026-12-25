"""Eligibility changes the contract, never the underlying research scores."""
from dataclasses import replace
from uuid import uuid4

import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from test_auth import setup, bootstrap
from test_experiences import participant, create, read, patch, activity
from test_feedback import send
from test_personalization import edit, control, status
from healingpath.api import app
from healingpath.db_models import Experience, Feedback, PersonalizationUpdate
from healingpath.eligibility import CONTRACT, eligible_results
from healingpath.experience_schemas import parse_snapshot
from healingpath.models import CurrentState, Preferences
from healingpath.recommendation import rank_spots, calculate_user_need_vector
from healingpath.sample_spots import SAMPLE_SPOTS
from healingpath.route_provider import get_route_provider

PREFS = dict(green_pref=.7, water_pref=.6, open_pref=.5)
DEFAULT = dict(stress_level=7, cognitive_fatigue=6, social_need=0)
ZERO = dict(stress_level=0, cognitive_fatigue=0, social_need=5)


def scored(state=DEFAULT, prefs=PREFS, time=60):
    return rank_spots(CurrentState(**state), Preferences(**prefs), [s.spot for s in SAMPLE_SPOTS], time)


@pytest.mark.parametrize('count', range(7))
def test_exact_positive_eligibility_no_zero_fill_or_epsilon(count):
    ranked = scored()
    rows = [replace(r, final_score=(5e-324 if i < count else 0.0)) for i, r in enumerate(ranked)]
    status, eligible = eligible_results(ranked[0].user_need_vector, rows)
    assert eligible == rows[:count]  # Includes sub-display-precision positive scores.
    assert status == ('no_match' if count == 0 else 'ok' if count == 6 else 'partial')


@pytest.mark.parametrize('state,prefs,time,expected,count', [
    (DEFAULT, PREFS, 60, 'ok', 6),
    (dict(stress_level=5,cognitive_fatigue=5,social_need=0), PREFS, 15, 'partial', 1),
    (DEFAULT, PREFS, 10, 'no_match', 0),
    (ZERO, dict(green_pref=0,water_pref=0,open_pref=0), 60, 'insufficient_need', 0),
    (dict(stress_level=10,cognitive_fatigue=10,social_need=-5), PREFS, 60, 'ok', 6),
])
def test_demo_contract_exact_scores_and_distinct_empty_states(participant, state, prefs, time, expected, count):
    c,e,a=participant
    body=c.post('/api/recommendations',json=dict(state=state,profile=prefs,max_accept_min=time)).json()
    ranked=scored(state,prefs,time)
    eligible=[r for r in ranked if r.final_score>0][:6]
    assert body['recommendation_contract']==CONTRACT and body['status']==expected
    assert len(body['recommendations'])==len(body['explanation']['spots'])==count
    assert body['explanation']['status']==expected
    assert body['user_need_vector']==list(ranked[0].user_need_vector)
    for actual,r in zip(body['recommendations'],eligible):
        assert all(actual[k]==getattr(r,k) for k in ('spot_id','rank','match_score','feasibility','final_score','distance_factor','difficulty_penalty'))
    with Session(e) as db:assert db.scalar(select(func.count()).select_from(Experience))==0
    assert a.calls==0


def test_default_order_and_soft_travel_reference_are_preserved(participant):
    c,_,_=participant
    result=c.post('/api/recommendations',json=dict(state=DEFAULT,profile=PREFS,max_accept_min=60)).json()
    assert [r['spot_id'] for r in result['recommendations']]==[
        r.spot_id for r in scored()[:6]]
    # T is not a hard filter: at T=15 Sorakuen's reference time is 15 minutes.
    # Construct T=14 to explicitly verify a result beyond the stated reference.
    result=c.post('/api/recommendations',json=dict(state=DEFAULT,profile=PREFS,max_accept_min=14)).json()
    assert any(r['travel_time_min']>14 and r['final_score']>0 for r in result['recommendations'])


@pytest.mark.parametrize('time,state,prefs,expected', [
    (60, DEFAULT, PREFS, 'ok'), (15, DEFAULT, PREFS, 'partial'),
    (10, DEFAULT, PREFS, 'no_match'),
    (60, ZERO, dict(green_pref=0,water_pref=0,open_pref=0), 'insufficient_need'),
])
def test_registered_snapshot_retry_and_profile_independent_reproduction(participant,time,state,prefs,expected):
    c,e,a=participant
    edit(c,**prefs,max_accept_min=time)
    key=str(uuid4());r=create(c,client_request_id=key,current_state=state)
    assert r.status_code==200
    body=r.json();id=body['experience_id'];before=read(c,id)
    assert body['status']==expected and before['versions']['snapshot_schema']=='experience-v3'
    assert before['versions']['recommendation_contract']==CONTRACT
    assert len(before['top6_snapshot'])==len(body['recommendations'])
    edit(c,green_pref=.55,max_accept_min=120)
    again=create(c,client_request_id=key,current_state=DEFAULT,emotion_text='synthetic ignored retry')
    assert again.json()==body and read(c,id)==before and a.calls==0
    assert c.get('/api/experiences/'+id+'/explanation').json()==body['explanation']
    with Session(e) as db:assert db.scalar(select(func.count()).select_from(Experience))==1


@pytest.mark.parametrize('zero_need', [False, True])
def test_empty_results_block_selection_journey_arrival_feedback_and_learning(participant,zero_need):
    c,e,a=participant;control(c,'enable')
    edit(c,**(dict(green_pref=0,water_pref=0,open_pref=0,max_accept_min=60) if zero_need else dict(max_accept_min=10)))
    learning=status(c)
    with Session(e) as db:events_before=db.scalar(select(func.count()).select_from(PersonalizationUpdate))
    result=create(c,current_state=ZERO if zero_need else DEFAULT).json();id=result['experience_id']
    assert not result['recommendations']
    stale=scored()[0].spot_id
    assert patch(c,id,dict(selected_spot_id=stale)).status_code==422
    assert patch(c,id,activity(stale)).status_code==409
    class Never:
        name,enabled,timeout_seconds='fake',True,1
        async def route(self,*args):raise AssertionError('Empty outcome must never route')
    app.dependency_overrides[get_route_provider]=Never
    assert c.post('/api/experiences/'+id+'/journey',headers=bootstrap(c),json=dict(
        spot_id=stale,origin=dict(latitude=34.694,longitude=135.195),mode='walking')).status_code==409
    assert send(c,id,dict(overall_satisfaction=4)).status_code==409
    retry=c.post('/api/experiences/'+id+'/feedback/process',headers=bootstrap(c),json={})
    assert retry.status_code==404 and retry.json()['detail']=='feedback_not_found'
    saved=read(c,id)
    assert saved['selected_spot_id'] is None and saved['arrival_confirmed'] is None and saved['activity_family'] is None
    assert saved['ended_at'] is None and saved['journey_practicality']=='unknown'
    with Session(e) as db:
        assert db.scalar(select(func.count()).select_from(Feedback))==0
        assert db.scalar(select(func.count()).select_from(PersonalizationUpdate))==events_before
    assert status(c)==learning


def test_partial_selection_and_valid_feedback_remain_usable(participant):
    c,e,a=participant;control(c,'enable');edit(c,max_accept_min=15)
    body=create(c).json();id=body['experience_id'];assert body['status']=='partial'
    only=body['recommendations'][0]['spot_id']
    excluded=next(r.spot_id for r in scored(time=15) if r.final_score==0)
    assert patch(c,id,dict(selected_spot_id=excluded)).status_code==422
    assert patch(c,id,dict(selected_spot_id=only)).status_code==200
    assert patch(c,id,activity(only)).status_code==200
    result=send(c,id,dict(environment_match=5,choose_similar_again=True))
    assert result.status_code==200 and result.json()['personalization_processing']['decision']['reason']=='APPLIED'
    assert status(c)['evidence_count']==1


@pytest.mark.parametrize('schema', ['experience-v1','experience-v2'])
def test_historical_zero_score_top6_remains_exact_and_explainable(participant,schema,monkeypatch):
    c,e,a=participant;first=create(c).json();id=first['experience_id']
    # Reproduce the pre-4.8B snapshot contract, including its six zero scores.
    with Session(e) as db:
        row=db.get(Experience,id)
        p=dict(row.profile_snapshot);p['max_accept_min']=10
        if schema=='experience-v1':
            p={k:v for k,v in p.items() if k in ('base','request','effective','max_accept_min','transport_mode','profile_revision')}
            p['personalization_revision']=None
        row.profile_snapshot=p
        row.versions={**{k:v for k,v in row.versions.items() if k!='recommendation_contract'},'snapshot_schema':schema,
            'personalization_rule':None if schema=='experience-v1' else row.versions['personalization_rule']}
        state=CurrentState(**row.state_snapshot['effective']);prefs=Preferences(**p['effective'])
        row.top6_snapshot=[{k:getattr(r,k) for k in ('spot_id','rank','match_score','feasibility','final_score')}
            for r in rank_spots(state,prefs,[s.spot for s in SAMPLE_SPOTS],10)[:6]]
        db.commit()
    before=read(c,id)
    def never(*args,**kwargs):raise AssertionError('Historical reads must not rerank/analyse')
    monkeypatch.setattr('healingpath.experiences.rank_spots',never)
    monkeypatch.setattr('healingpath.experiences.resolve_analysis',never)
    response=create(c,client_request_id=before['client_request_id']).json()
    assert response['recommendation_contract']=='legacy-top6-v1' and len(response['recommendations'])==6
    assert all(r['final_score']==0 for r in response['recommendations'])
    ex=c.get('/api/experiences/'+id+'/explanation').json()
    assert ex['version']=='recommendation-explanation-v1' and len(ex['spots'])==6 and 'status' not in ex
    assert read(c,id)==before
    assert patch(c,id,dict(selected_spot_id=before['top6_snapshot'][0]['spot_id'])).status_code==200


def test_v3_snapshot_rejects_zero_fill_and_noncontiguous_rank(participant):
    c,_,_=participant;body=create(c).json();data=read(c,body['experience_id'])
    closed={k:data[k] for k in ('state_snapshot','profile_snapshot','analysis_snapshot','versions','top6_snapshot')}
    for change in (dict(final_score=0),dict(rank=6)):
        broken={**closed,'top6_snapshot':[{**closed['top6_snapshot'][0],**change}]}
        with pytest.raises(ValueError):parse_snapshot(broken)
