"""Offline supported-only activity projection; production never reads evidence."""
import json
from pathlib import Path
from scripts.analyze_journey_metadata import CANDIDATE_PATH, read_json

OUTPUT = Path(__file__).resolve().parent.parent / 'data/activity_metadata.json'
CAPABILITIES = ('water_observation', 'greenery_observation', 'tree_observation',
                'wide_view_observation', 'independent_pause', 'short_low_effort_walk', 'seated_rest')


def project(records):
    result = []
    for row in records:
        assert row['runtime_policy_review_status'] == 'RESEARCHER_APPROVED'
        capabilities = row['activity_capabilities']
        assert set(capabilities) == set(CAPABILITIES)
        supported = []
        for key in CAPABILITIES:
            value = capabilities[key]
            assert value['status'] in ('supported', 'unknown', 'unsupported')
            if value['status'] == 'supported':
                assert value['area_scope'] and value['area_scope'] != 'UNRESOLVED'
                supported.append({'capability': key, 'area': value['area_scope']})
        result.append({'spot_id': row['spot_id'], 'supported': supported})
    return result


if __name__ == '__main__':
    OUTPUT.write_text(json.dumps(project(read_json(CANDIDATE_PATH)), ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
