import json
from scripts.analyze_journey_metadata import CANDIDATE_PATH, read_json
from scripts.build_activity_metadata import OUTPUT, CAPABILITIES, project


def test_activity_projection_is_exact_supported_only_and_coordinate_free():
    source = read_json(CANDIDATE_PATH)
    runtime = read_json(OUTPUT)
    assert runtime == project(source) and len(runtime) == 18
    for row, evidence in zip(runtime, source):
        assert set(row) == {'spot_id', 'supported'}
        assert {v['capability'] for v in row['supported']} == {
            k for k, v in evidence['activity_capabilities'].items() if v['status'] == 'supported'}
        for value in row['supported']:
            assert value['capability'] in CAPABILITIES
            assert set(value) == {'capability', 'area'}
            assert value['area'] == evidence['activity_capabilities'][value['capability']]['area_scope']
    assert not any(k in json.dumps(runtime) for k in ('latitude', 'longitude', 'evidence_note', 'source_ids'))
