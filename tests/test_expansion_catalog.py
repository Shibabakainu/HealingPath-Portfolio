"""Staged destinations must never leak into active ranking or travel metadata."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil

from fastapi.testclient import TestClient
import pytest

from healingpath.expansion_catalog import DATA_PATH, ExpansionCatalog, load_expansion_catalog
from healingpath.sample_spots import SAMPLE_SPOTS
from healingpath.deployment import create_app
from scripts.build_public import PUBLIC, ROOT, build, public_name

IDS = [
    'tokyo-shinjuku-gyoen', 'tokyo-mizumoto-park', 'tokyo-showa-kinen-park',
    'tokyo-inokashira-park', 'tokyo-koganei-park', 'tokyo-mount-takao',
    'osaka-minoo-park', 'osaka-expo-commemoration-park', 'osaka-nagai-botanical-garden',
    'osaka-tsurumi-ryokuchi', 'osaka-castle-park', 'osaka-hattori-ryokuchi',
]


def test_catalog_order_regions_bilingual_and_reference_metadata():
    catalog = load_expansion_catalog()
    assert [s.spot_id for s in catalog.spots] == IDS
    assert [s.region for s in catalog.spots] == ['tokyo']*6+['osaka']*6
    for spot in catalog.spots:
        assert spot.name.ja != spot.name.en and spot.description.ja != spot.description.en
        assert spot.annotation_notes.ja and spot.annotation_notes.en
        assert spot.access_caveats.ja and spot.access_caveats.en
        assert spot.difficulty_notes.ja and spot.difficulty_notes.en
        assert spot.location.identity and spot.location.source_revision > 0
        assert spot.location.source_precision_degrees > 0
        assert all(ref.checked_on == '2026-11-09' for ref in spot.references)
        assert spot.researcher_review == 'PROVISIONAL'
        assert spot.activation_status == 'STAGED_ORIGIN_REQUIRED'
        assert not spot.canonical_ranking_active and not spot.internal_route_ready
    vectors = {(s.greenery, s.water, s.tree_density, s.quietness, s.openness) for s in catalog.spots}
    assert len(vectors) >= 8
    assert sum(s.difficulty >= 5 for s in catalog.spots) == 2


@pytest.mark.parametrize('field', ['greenery', 'water', 'tree_density', 'quietness', 'openness'])
@pytest.mark.parametrize('value', [-.25, 1.25, .55, float('nan'), float('inf'), True, '0.5'])
def test_invalid_environmental_values_rejected(field, value):
    raw = json.loads(DATA_PATH.read_text(encoding='utf-8'))
    raw['spots'][0][field] = value
    with pytest.raises(ValueError):
        ExpansionCatalog.model_validate(raw)


@pytest.mark.parametrize('change', [
    {'travel_time_min': 0}, {'travel_time_min': 120}, {'distance_min': 0},
    {'canonical_ranking_active': True}, {'internal_route_ready': True},
    {'researcher_review': 'APPROVED'}, {'region': 'osaka'}, {'prefecture': 'JP-27'},
    {'difficulty': 0}, {'difficulty': 11}, {'difficulty': True},
    {'name': {'ja': '', 'en': 'Example'}},
])
def test_unsafe_activation_legacy_travel_and_invalid_identity_rejected(change):
    raw = json.loads(DATA_PATH.read_text(encoding='utf-8'))
    raw['spots'][0].update(change)
    with pytest.raises(ValueError):
        ExpansionCatalog.model_validate(raw)


@pytest.mark.parametrize('change', [
    {'latitude': float('nan')}, {'longitude': float('inf')}, {'latitude': -91},
    {'longitude': 181}, {'latitude': 34.7}, {'kind': 'APPROVED_ENTRANCE'},
    {'source_url': 'https://www.wikidata.org/wiki/Q1'},
])
def test_bad_location_or_false_entrance_claim_rejected(change):
    raw = json.loads(DATA_PATH.read_text(encoding='utf-8'))
    raw['spots'][0]['location'].update(change)
    with pytest.raises(ValueError):
        ExpansionCatalog.model_validate(raw)


def test_duplicate_ids_rejected():
    raw = json.loads(DATA_PATH.read_text(encoding='utf-8'))
    raw['spots'].append(deepcopy(raw['spots'][0]))
    with pytest.raises(ValueError):
        ExpansionCatalog.model_validate(raw)


def test_original_eighteen_byte_identical_and_expansion_inactive():
    assert hashlib.sha256((ROOT/'data/spots.json').read_bytes()).hexdigest() == '591ba23064f758872f3863814a323c7f5b397f8c98d75e51a6532a0892d9184c'
    assert len(SAMPLE_SPOTS) == 18
    assert not set(IDS) & {s.spot.spot_id for s in SAMPLE_SPOTS}
    assert not any('travel_time_min' in s.model_dump() for s in load_expansion_catalog().spots)
    # Loading staged data cannot alter real API ranking, or grant Journey access.
    from healingpath.api import app
    with TestClient(app) as client:
        body = client.post('/api/recommendations', json={
            'state': {'stress_level': 7, 'cognitive_fatigue': 6, 'social_need': 0},
            'profile': {'green_pref': .7, 'water_pref': .6, 'open_pref': .5},
            'max_accept_min': 60,
        }).json()
        assert len(body['recommendations']) == 6
        assert not set(IDS) & {s['spot_id'] for s in body['recommendations']}


def test_delivery_export_contains_webps_but_not_catalog_sources_or_private_files(tmp_path):
    for name in PUBLIC:
        target = tmp_path/name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT/name, target)
    for id in IDS:
        name = f'assets/spots/{id}-01.webp'
        assert public_name(name)
        target = tmp_path/name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT/name, target)
    denied = ['data/spot_expansion_catalog.json', 'build/downloads/source.jpg',
              'assets/spots/resercher_photos/originals/kappa_bridge.jpg']
    for name in denied:
        target = tmp_path/name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b'synthetic private source probe')
        assert not public_name(name)
    exported = build(tmp_path)
    with TestClient(create_app(exported)) as client:
        for id in IDS:
            response = client.get(f'/assets/spots/{id}-01.webp')
            assert response.status_code == 200 and response.content[8:12] == b'WEBP'
        for name in denied:
            assert not (exported/name).exists()
            assert client.get('/'+name).status_code == 404
