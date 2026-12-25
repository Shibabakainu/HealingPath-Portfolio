"""Offline deployment packaging/operations; no cloud, provider or participant DB."""
from contextlib import closing
import importlib.metadata
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import pytest
from fastapi.testclient import TestClient
from test_auth import setup
from scripts import build_public as assets
from scripts import deployment as operations
from healingpath.deployment import create_app


@pytest.fixture
def exported(tmp_path):
    root=tmp_path/'source';root.mkdir()
    for name in assets.PUBLIC:
        target=root/name;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(assets.ROOT/name,target)
    image=root/'assets'/'sample.svg';image.parent.mkdir();image.write_text('<svg/>')
    (root/'assets'/'private.txt').write_text('harmless probe')
    (root/'assets'/'.hidden').mkdir();(root/'assets'/'.hidden'/'sample.svg').write_text('<svg/>')
    (root/'requirements.txt').write_text('harmless probe')
    return assets.build(root)


def test_public_export_exact_and_removes_stale_files(exported):
    names={p.relative_to(exported).as_posix() for p in exported.rglob('*') if p.is_file()}
    assert names==set(assets.PUBLIC)|{'assets/sample.svg'}
    (exported/'stale-private.txt').write_text('harmless probe')
    assets.build(exported.parent.parent)
    assert not (exported/'stale-private.txt').exists()


@pytest.mark.parametrize('path',[
    '/requirements.txt','/docs/phase_4_7b2_explainable_recommendation.md',
    '/healingpath/auth.py','/tests/test_auth.py','/migrations/env.py','/.git/config',
    '/.env.synthetic-probe','/runtime/synthetic-probe.db','/backups/synthetic-probe.db',
    '/assets/private.txt','/assets/.hidden/sample.svg','/assets/%2e%2e/requirements.txt',
    '/assets/%252e%252e/requirements.txt','/assets/%5c..%5crequirements.txt',
    '/openapi.json', '/docs',
])
def test_same_origin_private_paths_denied(exported,path):
    with TestClient(create_app(exported)) as client:
        assert client.get(path).status_code==404


def test_same_origin_public_and_api_dispatch(exported):
    with TestClient(create_app(exported),follow_redirects=False) as client:
        assert client.get('/').headers['location']=='/index.html'
        for name in assets.PUBLIC|{'assets/sample.svg'}:
            assert client.get('/'+name).status_code==200
            assert client.head('/'+name).status_code==200
        assert client.get('/api/health').json()=={'status':'ok'}
        assert client.post('/explanation.js').status_code==404


def test_same_origin_cookie_policy_and_csrf(setup,exported,monkeypatch):
    monkeypatch.setenv('HEALINGPATH_COOKIE_SECURE','true')
    monkeypatch.setenv('HEALINGPATH_TRUSTED_ORIGINS','https://verification.invalid')
    with TestClient(create_app(exported),base_url='https://verification.invalid') as client:
        response=client.get('/api/auth/csrf');cookie=response.headers['set-cookie'].lower()
        assert cookie.startswith('__host-healingpath=')
        assert 'secure' in cookie and 'httponly' in cookie and 'samesite=lax' in cookie
        assert 'path=/' in cookie and 'domain=' not in cookie
        token=response.json()['csrf_token']
        assert client.post('/api/auth/logout').status_code==403
        assert client.post('/api/auth/logout',headers={'Origin':'https://untrusted.invalid','X-CSRF-Token':token}).status_code==403
        assert client.post('/api/auth/logout',headers={'Origin':'https://verification.invalid','X-CSRF-Token':token}).status_code==200


@pytest.fixture
def deployment_path(tmp_path,monkeypatch):
    path=tmp_path/'private'/'synthetic.db'
    monkeypatch.setenv('HEALINGPATH_DATABASE_URL','sqlite:///'+str(path))
    monkeypatch.setenv('HEALINGPATH_COOKIE_SECURE','true')
    monkeypatch.setenv('HEALINGPATH_TRUSTED_ORIGINS','https://verification.invalid')
    monkeypatch.setenv('HEALINGPATH_TEXT_ANALYSIS_ENABLED','false')
    monkeypatch.setenv('HEALINGPATH_ROUTES_ENABLED','false')
    monkeypatch.delenv('GOOGLE_MAPS_BROWSER_API_KEY',raising=False)
    monkeypatch.delenv('GOOGLE_MAPS_ROUTES_API_KEY',raising=False)
    return path


@pytest.mark.parametrize('origin',[
    '', 'http://verification.invalid','https://verification.invalid/',
    'https://user:pass@verification.invalid','https://*.invalid',
    'https://verification.invalid,https://other.invalid',
    'https://verification.invalid/path','https://verification.invalid?query',
    'https://verification.invalid#fragment','https://verification.invalid:99999',
    'https://verification.invalid other',
])
def test_unsafe_deployment_origin_refused(deployment_path,monkeypatch,origin):
    monkeypatch.setenv('HEALINGPATH_TRUSTED_ORIGINS',origin)
    with pytest.raises(ValueError):operations.configuration()


@pytest.mark.parametrize('key,value',[
    ('HEALINGPATH_COOKIE_SECURE','false'),('HEALINGPATH_DATABASE_URL',''),
    ('HEALINGPATH_DATABASE_URL','sqlite:///relative.db'),
    ('HEALINGPATH_DATABASE_URL','sqlite:///'+str(assets.ROOT/'runtime'/'synthetic.db')),
])
def test_unsafe_storage_cookie_configuration_refused(deployment_path,monkeypatch,key,value):
    monkeypatch.setenv(key,value)
    with pytest.raises(ValueError):operations.configuration()


def test_enabled_providers_require_separate_configuration(deployment_path,monkeypatch):
    monkeypatch.setenv('HEALINGPATH_TEXT_ANALYSIS_ENABLED','true')
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    with pytest.raises(ValueError):operations.configuration()
    monkeypatch.setenv('HEALINGPATH_TEXT_ANALYSIS_ENABLED','false')
    monkeypatch.setenv('HEALINGPATH_ROUTES_ENABLED','true')
    with pytest.raises(ValueError):operations.configuration()
    monkeypatch.setenv('GOOGLE_MAPS_ROUTES_API_KEY','synthetic-only')
    monkeypatch.setenv('GOOGLE_MAPS_BROWSER_API_KEY','synthetic-only')
    with pytest.raises(ValueError):operations.configuration()


def test_new_database_backup_wal_restore_and_no_overwrite(deployment_path):
    path=operations.configuration();operations.initialize_new(path)
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute('PRAGMA journal_mode=WAL').fetchone()[0]=='wal'
        connection.execute('PRAGMA user_version=17');connection.commit()
        backup=path.parent/'backup.db';operations.copy_database(path,backup)
    restored=path.parent/'verification'/'restored.db';operations.copy_database(backup,restored)
    for name in (path,backup,restored):
        operations.check_database(name)
        with closing(sqlite3.connect(name)) as connection:
            assert connection.execute('PRAGMA user_version').fetchone()[0]==17
    before=path.read_bytes()
    with pytest.raises(FileExistsError):operations.initialize_new(path)
    with pytest.raises(FileExistsError):operations.copy_database(backup,path)
    with pytest.raises(ValueError):operations.copy_database(path,Path('relative.db'))
    assert path.read_bytes()==before


def test_existing_unmigrated_database_refused(deployment_path):
    deployment_path.parent.mkdir();deployment_path.touch()
    with pytest.raises(FileExistsError):operations.initialize_new(deployment_path)
    with pytest.raises(sqlite3.Error):operations.check_database(deployment_path)
    assert deployment_path.stat().st_size==0


def test_worker_count_and_sensitive_logs_cannot_be_inherited(deployment_path,monkeypatch,tmp_path):
    class Started(Exception):pass
    root=tmp_path/'source';(root/'build'/'public').mkdir(parents=True)
    (root/'build'/'public'/'HealingPath_Prototype.html').write_text('synthetic')
    monkeypatch.setattr(operations,'ROOT',root)
    monkeypatch.setattr(operations,'configuration',lambda:deployment_path)
    monkeypatch.setattr(operations,'check_database',lambda p:None)
    monkeypatch.setattr(os,'chdir',lambda p:None)
    monkeypatch.setenv('WEB_CONCURRENCY','8');monkeypatch.setenv('PORT','10000')
    def execute(binary,args):
        assert args[args.index('--workers')+1]=='1'
        assert '--no-proxy-headers' in args and '--no-access-log' in args
        assert args[args.index('--limit-concurrency')+1]=='32'
        assert os.environ['HEALINGPATH_ENVIRONMENT']=='production'
        raise Started()
    monkeypatch.setattr(os,'execv',execute)
    monkeypatch.setattr(sys,'argv',['deployment','start'])
    with pytest.raises(Started):operations.main()


def test_deployment_lock_matches_current_runtime_versions():
    for line in (assets.ROOT/'deploy'/'requirements.lock').read_text().splitlines():
        if line and not line.startswith('#'):
            name,version=line.split('==')
            assert importlib.metadata.version(name)==version


def test_backup_before_upgrade_preserves_known_old_schema(deployment_path):
    from alembic import command
    deployment_path.parent.mkdir()
    command.upgrade(operations.alembic_config(),'9d74c2e61a05')
    with pytest.raises(ValueError):operations.check_database(deployment_path)
    backup=deployment_path.parent/'before-upgrade.db'
    operations.copy_database(deployment_path,backup)
    with closing(sqlite3.connect(backup)) as c:
        assert c.execute('SELECT version_num FROM alembic_version').fetchone()[0]=='9d74c2e61a05'
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    command.upgrade(operations.alembic_config(),'head');operations.check_database(deployment_path)
    with closing(sqlite3.connect(backup)) as c:
        assert c.execute('SELECT version_num FROM alembic_version').fetchone()[0]=='9d74c2e61a05'


def test_unknown_revision_not_backed_up_or_started(deployment_path):
    operations.initialize_new(deployment_path)
    with closing(sqlite3.connect(deployment_path)) as c:c.execute("UPDATE alembic_version SET version_num='unknown'");c.commit()
    with pytest.raises(ValueError):operations.check_database(deployment_path)
    output=deployment_path.parent/'refused.db'
    with pytest.raises(ValueError):operations.copy_database(deployment_path,output)
    assert not output.exists()


def test_readiness_checks_db_without_creating_or_migrating(deployment_path):
    from healingpath.api import app
    with TestClient(app) as c:
        assert c.get('/api/health').status_code==200
        assert c.get('/api/ready').status_code==503
        assert not deployment_path.exists()
        operations.initialize_new(deployment_path)
        r=c.get('/api/ready');assert r.status_code==200 and r.json()=={'status':'ready'}
        assert r.headers['cache-control']=='no-store'
        with closing(sqlite3.connect(deployment_path)) as db:db.execute("UPDATE alembic_version SET version_num='9d74c2e61a05'");db.commit()
        assert c.get('/api/ready').status_code==503
        assert c.get('/api/health').status_code==200
        deployment_path.write_bytes(b'not a SQLite database')
        r=c.get('/api/ready');assert r.status_code==503 and r.json()=={'status':'not_ready'}


def test_failed_migration_is_not_recreated_or_started(deployment_path,monkeypatch):
    def broken(*args):raise RuntimeError('synthetic migration failure')
    monkeypatch.setattr(operations.command,'upgrade',broken)
    with pytest.raises(ValueError,match='initialization failed'):operations.initialize_new(deployment_path)
    assert deployment_path.exists()
    with pytest.raises(FileExistsError):operations.initialize_new(deployment_path)
    with pytest.raises(sqlite3.Error):operations.check_database(deployment_path)


def test_native_mode_still_requires_storage_under_render_disk(deployment_path,monkeypatch):
    monkeypatch.setenv('RENDER','true')
    monkeypatch.setenv('HEALINGPATH_PROXY_MODE','render-native')
    monkeypatch.setenv('HEALINGPATH_RENDER_TRUST_WORKSPACE','true')
    monkeypatch.setenv('RENDER_EXTERNAL_HOSTNAME','healing-path.onrender.com')
    monkeypatch.setenv('HEALINGPATH_TRUSTED_ORIGINS','https://healing-path.onrender.com')
    with pytest.raises(ValueError,match='below the private /var/data mount'):
        operations.configuration()  # Fixture DB is outside /var/data, not a Render disk.


def test_first_start_flag_initializes_once_and_restart_keeps_existing_db(deployment_path,monkeypatch,tmp_path):
    class Started(Exception):pass
    root=tmp_path/'public-source';(root/'build'/'public').mkdir(parents=True)
    (root/'build'/'public'/'HealingPath_Prototype.html').write_text('synthetic')
    monkeypatch.setattr(operations,'ROOT',root)
    monkeypatch.setattr(operations,'configuration',lambda:deployment_path)
    monkeypatch.setattr(operations,'alembic_config',lambda:operations.Config(str(assets.ROOT/'alembic.ini')))
    monkeypatch.setattr(os,'chdir',lambda p:None)
    monkeypatch.setattr(sys,'argv',['deployment','start','--initialize-new-database'])
    def execute(binary,args):
        assert args[args.index('--workers')+1]=='1'
        assert '--no-proxy-headers' in args and '--no-access-log' in args
        assert 'healingpath.deployment:app' in args
        raise Started()
    monkeypatch.setattr(os,'execv',execute)
    with pytest.raises(Started):operations.main()
    assert deployment_path.with_name(deployment_path.name+'.bootstrap-started').is_file()
    with closing(sqlite3.connect(deployment_path)) as db:
        db.execute('PRAGMA user_version=19');db.commit()
    before=deployment_path.read_bytes()
    def no_second_init(path):raise AssertionError('Existing database must not be initialized again')
    monkeypatch.setattr(operations,'initialize_new',no_second_init)
    with pytest.raises(Started):operations.main()
    assert deployment_path.read_bytes()==before
    monkeypatch.setattr(sys,'argv',['deployment','start'])
    with pytest.raises(Started):operations.main()
    assert deployment_path.read_bytes()==before


def test_first_start_marker_blocks_recreation_after_database_loss(deployment_path):
    operations.initialize_first_start(deployment_path)
    deployment_path.unlink()  # Only this fixture's disposable database.
    with pytest.raises(FileExistsError):operations.initialize_first_start(deployment_path)
    assert not deployment_path.exists()


def test_failed_first_start_keeps_marker_and_never_retries(deployment_path,monkeypatch):
    def broken(path):raise ValueError('synthetic initialization failure')
    monkeypatch.setattr(operations,'initialize_new',broken)
    with pytest.raises(ValueError):operations.initialize_first_start(deployment_path)
    assert deployment_path.with_name(deployment_path.name+'.bootstrap-started').is_file()
    with pytest.raises(FileExistsError):operations.initialize_first_start(deployment_path)
