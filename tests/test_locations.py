"""Trusted station presets and official transit access, never guessed entrances."""
from copy import deepcopy
import hashlib
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from healingpath.expansion_catalog import load_expansion_catalog
from healingpath.locations import (
    ARRIVALS, ORIGINS, DATA, Arrival, ArrivalRegistry, Origin, OriginRegistry,
    arrival_for, origin_for, origins,
)


def test_thirteen_presets_have_official_identities_and_attributed_coordinates():
    assert list(ORIGINS) == [
        'kobe-sannomiya', 'kobe-station', 'rokko', 'nishinomiya-kitaguchi',
        'osaka-umeda', 'namba', 'tennoji', 'shin-osaka', 'tokyo-station',
        'shinjuku', 'shibuya', 'ikebukuro', 'tachikawa',
    ]
    assert origins() == tuple(ORIGINS.values())
    assert [o.region for o in origins()] == ['kobe']*4+['osaka']*4+['tokyo']*5
    for origin in origins():
        assert origin_for(origin.origin_id) is origin
        assert origin.label.ja and origin.label.en and origin.label.ja != origin.label.en
        assert origin.region_label.ja and origin.region_label.en
        assert origin.official_url.startswith('https://')
        assert origin.coordinate_source_url.startswith('https://www.wikidata.org/wiki/Q')
        assert origin.coordinate_source_revision > 0
        assert origin.kind == 'public_station_reference'
    assert origin_for('user typed address') is None
    assert origin_for('') is None


@pytest.mark.parametrize('change', [
    {'latitude': float('nan')}, {'longitude': float('inf')},
    {'latitude': -91}, {'longitude': 181}, {'latitude': True},
    {'region': 'unverified'}, {'region': 'tokyo'},
    {'official_url': 'http://example.invalid'},
    {'coordinate_source_revision': 0}, {'coordinate_precision_degrees': -1},
    {'origin_id': '../private'}, {'origin_id': 'untrusted text'},
    {'label': {'ja': '', 'en': 'Empty'}}, {'private_address': 'not supported'},
])
def test_invalid_origin_metadata_rejected(change):
    raw = ORIGINS['kobe-station'].model_dump()
    raw.update(change)
    with pytest.raises(ValueError):
        Origin.model_validate(raw)


def test_duplicate_or_incomplete_registry_rejected():
    raw = json.loads((DATA/'origin_registry.json').read_text(encoding='utf-8'))
    duplicated = deepcopy(raw)
    duplicated['origins'][1] = deepcopy(raw['origins'][0])
    with pytest.raises(ValueError):
        OriginRegistry.model_validate(duplicated)
    with pytest.raises(ValueError):
        OriginRegistry.model_validate({**raw, 'origins': raw['origins'][:12]})


def test_all_twelve_arrivals_have_specific_official_access_identity_and_limits():
    expanded = load_expansion_catalog()
    assert list(ARRIVALS) == [s.spot_id for s in expanded.spots]
    assert len(ARRIVALS) == 12
    for arrival in ARRIVALS.values():
        assert arrival_for(arrival.spot_id) is arrival
        assert arrival.label.ja and arrival.label.en
        assert arrival.notes.ja and arrival.notes.en
        assert arrival.remaining_access.ja and arrival.remaining_access.en
        assert arrival.official_access_url.startswith('https://')
        assert arrival.verification == 'OFFICIAL_ACCESS_IDENTITY'
        assert not arrival.internal_route_ready
        # Address targets are verified access identities, not facility centroids.
        assert set(arrival.waypoint.model_dump()) == {'address'}
        assert '日本' in arrival.waypoint.address
        assert '東京都' in arrival.waypoint.address if arrival.region == 'tokyo' else '大阪' in arrival.waypoint.address
        assert 'latitude' not in arrival.model_dump() and 'longitude' not in arrival.model_dump()
    assert '高尾山口駅' in ARRIVALS['tokyo-mount-takao'].waypoint.address
    assert '箕面駅' in ARRIVALS['osaka-minoo-park'].waypoint.address
    assert '山頂' not in ARRIVALS['tokyo-mount-takao'].waypoint.address
    assert '大滝' not in ARRIVALS['osaka-minoo-park'].waypoint.address
    assert arrival_for('unknown') is None


@pytest.mark.parametrize('change', [
    {'internal_route_ready': True}, {'region': 'kobe'},
    {'verification': 'GPS_ARRIVAL'}, {'kind': 'mountain_summit'},
    {'waypoint': {'latitude': 35.6, 'longitude': 139.2}},
    {'waypoint': {'address': ''}}, {'latitude': 35.6},
    {'official_access_url': 'javascript:alert(1)'},
])
def test_false_routing_or_arrival_claims_rejected(change):
    raw = ARRIVALS['tokyo-mount-takao'].model_dump()
    raw.update(change)
    with pytest.raises(ValueError):
        Arrival.model_validate(raw)


def test_duplicate_arrival_rejected():
    raw = json.loads((DATA/'discovery_arrivals.json').read_text(encoding='utf-8'))
    raw['arrivals'].append(deepcopy(raw['arrivals'][0]))
    with pytest.raises(ValueError):
        ArrivalRegistry.model_validate(raw)


def test_external_links_encode_only_trusted_destination_and_transit_mode():
    for arrival in ARRIVALS.values():
        parsed = urlsplit(arrival.external_url)
        assert parsed.scheme == 'https' and parsed.netloc == 'www.google.com'
        assert parsed.path == '/maps/dir/'
        assert parse_qs(parsed.query) == {
            'api': ['1'], 'destination': [arrival.waypoint.address], 'travelmode': ['transit'],
        }
        assert 'origin' not in parse_qs(parsed.query)


def test_original_reviewed_and_provisional_catalog_content_is_preserved():
    assert hashlib.sha256((DATA/'spots.json').read_bytes()).hexdigest() == '591ba23064f758872f3863814a323c7f5b397f8c98d75e51a6532a0892d9184c'
    # Git checks out JSON with CRLF on Windows. Normalize only line endings to
    # compare against the committed blob in both Windows and Linux checkouts.
    catalog = (DATA/'spot_expansion_catalog.json').read_bytes().replace(b'\r\n', b'\n')
    assert hashlib.sha256(catalog).hexdigest() == 'ab48f738166965afed48483ea00f320a6a13c63f48849c3a4c4fb8acb6422f11'
