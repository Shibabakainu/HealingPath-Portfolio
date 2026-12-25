"""Verified runtime dataset identity and the three immutable learning features."""
import hashlib,json
from dataclasses import asdict
from types import MappingProxyType
from .sample_spots import SAMPLE_SPOTS
from .personalization_rules import FeatureValues

CURRENT_DATASET_VERSION='sha256:'+hashlib.sha256(json.dumps([asdict(s) for s in SAMPLE_SPOTS],sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
CURRENT_FEATURES=MappingProxyType({s.spot.spot_id:FeatureValues(greenery=s.spot.greenery,water=s.spot.water,openness=s.spot.openness) for s in SAMPLE_SPOTS})

def historical_features(version,spot_id):
    # Only this bundled artifact is verified. Never substitute it for an unknown hash.
    return CURRENT_FEATURES.get(spot_id) if version==CURRENT_DATASET_VERSION else None
