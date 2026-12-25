"""Exact synthetic evidence and bounds; no database or providers."""
from fractions import Fraction
from itertools import permutations,product
import pytest
from pydantic import ValidationError
from healingpath.personalization_rules import (Statistics,FeatureValues,Decision,aggregate,
    adjustments,personalized,observation_units,DIMENSIONS)

FEATURES=FeatureValues(greenery=1,water=0,openness=.5)


def observe(state,rating=5,again=True,features=FEATURES):
    return aggregate(state,features,rating,again,DIMENSIONS)[0]


def test_first_ten_hundred_and_neutral_dimension():
    state=Statistics(enabled=True)
    for n in range(1,101):
        state=observe(state)
        a=adjustments(state)
        assert state.green_sum_units==8*n and state.water_sum_units==-8*n
        assert state.green_count==state.water_count==state.evidence_count==n
        assert state.open_count==state.open_sum_units==0
        assert a['green_pref']==float(Fraction(n,5*(7+n)))
        assert a['water_pref']==-a['green_pref'] and a['open_pref']==0
        if n==1:assert a['green_pref']==.025
        if n==10:assert a['green_pref']==pytest.approx(.11764705882352941)
    assert abs(adjustments(state)['green_pref'])<.2


@pytest.mark.parametrize('rating,again,feature',product(range(1,6),(True,False,None),(0,.25,.5,.75,1)))
def test_all_approved_evidence(rating,again,feature):
    expected=Fraction(rating-3,2)*(Fraction(1,2) if again is None else 1)*(2*Fraction(str(feature))-1)
    if rating==3 or (again is not None and (rating>3)!=again):expected=Fraction(0)
    assert observation_units(rating,again,feature)==expected*8


def test_cancellation_order_and_repeatability():
    observations=[(5,True),(1,False),(4,None),(2,None)]
    results=[]
    for order in permutations(observations):
        state=Statistics(enabled=True)
        for rating,again in order:state=observe(state,rating,again)
        results.append(state.model_dump())
    assert all(r==results[0] for r in results)
    assert adjustments(state)==dict(green_pref=0,water_pref=0,open_pref=0)
    assert state.green_count==4 and state.open_count==0


def test_each_observation_bound_for_all_possible_prior_sums():
    # Extremal sums suffice for the linear numerator. Verify every allowed new
    # unit at both extrema and cancellation for 0..100 accepted observations.
    for n in range(101):
        for total in {-8*n,0,8*n}:
            old=Fraction(total,40*(7+n))
            for unit in (-8,-4,-2,-1,1,2,4,8):
                new=Fraction(total+unit,40*(8+n))
                assert abs(new-old)<=Fraction(1,40) and abs(new)<Fraction(1,5)


def test_clamp_and_nonrubric_base_precision():
    state=observe(Statistics(enabled=True))
    assert personalized(dict(green_pref=.99,water_pref=.01,open_pref=.65),state)==dict(green_pref=1,water_pref=0,open_pref=.65)
    base=dict(green_pref=.55,water_pref=.6,open_pref=.65)
    assert personalized(base,Statistics())==base
    assert personalized(base,state)==dict(green_pref=.5750000000000001,water_pref=.575,open_pref=.65)


@pytest.mark.parametrize('value',[True,'0.5',.55,float('nan'),float('inf'),-1,2])
def test_invalid_feature_rejected(value):
    with pytest.raises((ValueError,ValidationError)):FeatureValues(greenery=value,water=0,openness=.5)
    with pytest.raises(ValueError):observation_units(5,True,value)


@pytest.mark.parametrize('change',[{'green_count':-1},{'green_sum_units':1},{'green_count':1,'green_sum_units':9,'evidence_count':1},
    {'green_count':1,'evidence_count':0},{'green_count':1,'evidence_count':1,'enabled':False},
    {'green_epoch':2},{'green_sum_units':True},{'evidence_count':1.5},{'revision':0},{'raw_text':'x'}])
def test_invalid_statistics_rejected(change):
    with pytest.raises(ValidationError):Statistics.model_validate({'enabled':True,**change})


def test_audit_context_closed():
    with pytest.raises(ValidationError):Decision(reason='APPLIED',coordinates=[0,0])
    with pytest.raises(ValidationError):Decision(reason='free text')
