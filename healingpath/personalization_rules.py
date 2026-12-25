"""Frozen prototype heuristic, pure arithmetic and closed audit structures."""
from fractions import Fraction
from typing import Annotated,Literal
from pydantic import BaseModel,ConfigDict,Field,StrictInt,StrictBool,model_validator,field_validator

RULE='environment-feedback-aggregate-v1'
DIMENSIONS=('green','water','open')
FEATURES=('greenery','water','openness')
class Closed(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True,allow_inf_nan=False)
Positive=Annotated[StrictInt,Field(ge=1)]
Nonnegative=Annotated[StrictInt,Field(ge=0)]
class Epochs(Closed):
    green: Positive
    water: Positive
    open: Positive
class Statistics(Closed):
    green_sum_units: StrictInt=0
    water_sum_units: StrictInt=0
    open_sum_units: StrictInt=0
    green_count: Nonnegative=0
    water_count: Nonnegative=0
    open_count: Nonnegative=0
    evidence_count: Nonnegative=0
    revision: Positive=1
    rule_version: Literal['environment-feedback-aggregate-v1']=RULE
    enabled: StrictBool=False
    green_epoch: Positive=1
    water_epoch: Positive=1
    open_epoch: Positive=1
    @model_validator(mode='after')
    def valid_statistics(self):
        for d in DIMENSIONS:
            n=getattr(self,d+'_count')
            if abs(getattr(self,d+'_sum_units'))>8*n or n>self.evidence_count or getattr(self,d+'_epoch')>self.revision:raise ValueError('invalid_statistics')
        if not self.enabled and any(getattr(self,d+'_count') for d in DIMENSIONS):raise ValueError('disabled_statistics')
        return self

class FeatureValues(Closed):
    greenery: Literal[0,.25,.5,.75,1]
    water: Literal[0,.25,.5,.75,1]
    openness: Literal[0,.25,.5,.75,1]
    @field_validator('*',mode='before')
    @classmethod
    def rubric_number(cls,value):
        if type(value) not in (int,float):raise ValueError('feature_number')
        return value

Reason=Literal['APPLIED','NEUTRAL_FEEDBACK','MISSING_ENVIRONMENT_FEEDBACK','CONFLICTING_ANSWERS',
    'PERSONALIZATION_DISABLED','INCOMPATIBLE_EXPERIENCE_VERSION','ARRIVAL_NOT_CONFIRMED',
    'HISTORICAL_DATASET_UNAVAILABLE','STALE_RESET_EPOCH','NEUTRAL_FEATURES',
    'MANUAL_PROFILE_EDIT','USER_RESET','USER_DISABLE','USER_ENABLE']
class Decision(Closed):
    reason: Reason
    eligible_dimensions: list[Literal['green','water','open']]=[]
    features: FeatureValues | None=None
    corroboration: Literal['CONSISTENT','MISSING','CONFLICTING'] | None=None
    source_revision: Positive | None=None
    profile_revision: Positive | None=None

def adjustments(state:Statistics):
    return {d+'_pref':float(Fraction(getattr(state,d+'_sum_units'),40*(7+getattr(state,d+'_count')))) for d in DIMENSIONS}

def personalized(base,state:Statistics):
    a=adjustments(state)
    return {k:max(0.,min(1.,v+(a[k] if state.enabled else 0.))) for k,v in base.items()}

def observation_units(rating,again,feature):
    if type(rating) is not int or rating not in range(1,6):raise ValueError('rating')
    if again is not None and type(again) is not bool:raise ValueError('corroboration')
    if type(feature) not in (int,float) or feature not in (0,.25,.5,.75,1):raise ValueError('feature')
    if rating==3 or (again is not None and (rating>3)!=again):return 0
    q=Fraction(1,2) if again is None else 1
    value=8*Fraction(rating-3,2)*q*(2*Fraction(str(feature))-1)
    assert value.denominator==1
    return value.numerator

def aggregate(state:Statistics,features:FeatureValues,rating,again,eligible):
    data=state.model_dump();accepted=[]
    for d,f in zip(DIMENSIONS,FEATURES):
        if d not in eligible:continue
        units=observation_units(rating,again,getattr(features,f))
        if units:
            data[d+'_sum_units']+=units;data[d+'_count']+=1;accepted.append(d)
    if accepted:data['evidence_count']+=1
    return Statistics.model_validate(data),accepted
