"""Local checks of the prepared runner. These are NOT Linux resource measurements."""
import importlib.util
import json
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('linux_verification',ROOT/'verification/render_starter/run.py')
runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)


def fake_cgroup(path,limit='536870912',quota='50000 100000'):
    for name,text in {'memory.max':limit,'cpu.max':quota,'memory.peak':'210000000',
        'cpu.stat':'usage_usec 2000000\nnr_throttled 5\n','memory.events':'oom 0\noom_kill 0\n'}.items():
        (path/name).write_text(text)


def test_cgroup_limit_parser_and_numeric_counters(tmp_path):
    fake_cgroup(tmp_path);snapshot=runner.cgroup(tmp_path)
    assert runner.valid_limits(snapshot)
    assert snapshot['memory_peak']==210000000 and snapshot['usage_usec']==2000000
    assert snapshot['oom']==snapshot['oom_kill']==0


@pytest.mark.parametrize('limit,quota',[('max','max 100000'),('1073741824','50000 100000'),('536870912','100000 100000')])
def test_unbounded_or_wrong_sized_runner_cannot_pass(tmp_path,limit,quota):
    fake_cgroup(tmp_path,limit,quota)
    assert not runner.valid_limits(runner.cgroup(tmp_path))


def test_manual_workflow_is_keyless_bounded_and_exports_only_reports():
    # JSON is intentional valid YAML 1.2, parsed without adding a YAML dependency.
    raw=(ROOT/'.github/workflows/render-starter-linux.yml').read_text()
    config=json.loads(raw)
    assert config['on']=={'workflow_dispatch':{}} and config['permissions']=={'contents':'read'}
    job=config['jobs']['verify'];assert job['runs-on']=='ubuntu-24.04' and job['timeout-minutes']==10
    commands='\n'.join(step.get('run','') for step in job['steps'])
    for flag in ('--memory=512m','--memory-swap=512m','--cpus=0.5','--network=none'):
        assert flag in commands
    assert '--publish' not in commands and 'docker push' not in commands and 'secrets.' not in raw
    export=next(step['with'] for step in job['steps'] if step.get('uses','').startswith('actions/upload-artifact'))
    assert export['path']=='build/render_starter_linux/*.json'
    assert job['steps'][0]['with']['persist-credentials'] is False
    assert 'oom_killed' in commands and 'linux_resource_verified' in commands


def test_build_context_is_explicit_and_excludes_private_sources():
    patterns=(ROOT/'.dockerignore').read_text().splitlines()
    assert next(p for p in patterns if p and not p.startswith('#'))=='**'
    assert not any(p.startswith('!') and any(x in p for x in ('.env','.venv','originals','runtime','backups')) for p in patterns)
    dockerfile=(ROOT/'verification/render_starter/Dockerfile').read_text()
    assert 'COPY . ' not in dockerfile and 'python:3.11.18-slim' in dockerfile
    assert 'pip check' in dockerfile and 'scripts.build_public' in dockerfile
    assert 'COPY assets' in dockerfile and '!assets/researcher_photos/public/*.webp' in patterns


def test_render_candidate_is_explicit_and_never_initializes_on_restart():
    text=(ROOT/'deploy/render.yaml').read_text()
    for setting in ('region: singapore','plan: 0.5c-512mb','numInstances: 1','sizeGB: 1','mountPath: /var/data','healthCheckPath: /api/ready'):
        assert setting in text
    assert 'startCommand: python -m scripts.deployment start\n' in text
    assert 'startCommand: python -m scripts.deployment start --initialize' not in text


def test_report_summary_never_contains_response_bodies_or_headers():
    rows=[(200,{'private':'must not export'},{'Set-Cookie':'must not export'},.1),
          (503,{'detail':'authentication_busy'},{'Retry-After':'1'},.2)]
    value=runner.summary(rows)
    assert value=={'statuses':{'200':1,'503':1},'expected_overloads':1,'unexpected_errors':0,'latency_max_seconds':.2,'latency_p50_seconds':.2}
    assert 'private' not in json.dumps(value) and 'Cookie' not in json.dumps(value)


def test_staging_observer_denies_all_and_never_returns_metadata(tmp_path):
    from fastapi.testclient import TestClient
    probe_spec=importlib.util.spec_from_file_location('ingress_probe',ROOT/'verification/render_starter/ingress_probe.py')
    probe=importlib.util.module_from_spec(probe_spec);probe_spec.loader.exec_module(probe)
    output=tmp_path/'private.jsonl'
    with TestClient(probe.observer(output),client=('192.0.2.1',123)) as client:
        for _ in range(35):
            r=client.get('/probe/forged-cf',headers={'CF-Connecting-IP':'198.51.100.4','X-Forwarded-Proto':'https','X-Forwarded-For':'203.0.113.2'})
            assert r.status_code==403 and r.json()=={'detail':'staging_closed'}
            assert '192.0.2.' not in r.text and '198.51.100.' not in r.text
        assert client.get('/api/health').status_code==200
        for path in ('/api/auth/csrf','/api/auth/register','/index.html','/api/ready'):
            assert client.get(path).status_code==403
    rows=[json.loads(line) for line in output.read_text().splitlines()]
    assert len(rows)==32 and rows[0]['socket_peer']=='192.0.2.1'
    assert rows[0]['forwarded_https'] and rows[0]['cf_count']==1
    assert '198.51.100.' not in output.read_text() and '203.0.113.' not in output.read_text()
    with pytest.raises(FileExistsError):probe.observer(output)


def test_verification_source_and_observations_are_never_public_assets():
    from scripts.build_public import public_name
    for name in ('.github/workflows/render-starter-linux.yml','verification/render_starter/probe.py',
        'verification/render_starter/ingress_probe.py','Dockerfile','.dockerignore','runtime/ingress-observation.jsonl'):
        assert not public_name(name)
