"""Explicit deployment operations. Never upgrade or overwrite an existing database."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import sys
from urllib.parse import urlsplit
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy.engine import make_url
from scripts.serve_frontend import ROOT
from healingpath.proxy import proxy_policy


def configuration():
    mode,_=proxy_policy()  # Fail startup on incomplete/unsafe trusted ingress config.
    origin = os.environ.get('HEALINGPATH_TRUSTED_ORIGINS', '')
    parsed = urlsplit(origin)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
        or parsed.path or parsed.query or parsed.fragment or ',' in origin or '*' in origin
        or '%' in origin or '\\' in origin or any(c.isspace() for c in origin)):
        raise ValueError('Set one exact HTTPS HEALINGPATH_TRUSTED_ORIGINS origin without a trailing slash')
    _ = parsed.port  # Reject malformed/out-of-range ports locally.
    if os.environ.get('HEALINGPATH_COOKIE_SECURE', '').lower() != 'true':
        raise ValueError('Deployment requires HEALINGPATH_COOKIE_SECURE=true')
    raw = os.environ.get('HEALINGPATH_DATABASE_URL', '')
    if not raw:
        raise ValueError('Set HEALINGPATH_DATABASE_URL explicitly; no runtime default in deployment')
    try:
        url = make_url(raw)
        path = Path(url.database or '')
        if url.drivername != 'sqlite' or url.host or url.username or url.password or url.query:
            raise ValueError()
    except Exception:
        raise ValueError('Use an absolute private sqlite:/// database path') from None
    if not path.is_absolute() or path.is_symlink() or path.resolve().is_relative_to(ROOT.resolve()):
        raise ValueError('Database must be an absolute private path outside the repository')
    if mode in ('render','render-native') and not path.resolve().is_relative_to(Path('/var/data').resolve()):
        raise ValueError('Render database must be below the private /var/data mount')
    if os.getenv('HEALINGPATH_PASSWORD_CONCURRENCY','2') not in ('1','2'):
        raise ValueError('Password concurrency must be 1 or 2')
    for name, fields in (
        ('HEALINGPATH_TEXT_ANALYSIS_ENABLED', ('OPENAI_API_KEY', 'HEALINGPATH_LLM_MODEL')),
        ('HEALINGPATH_ROUTES_ENABLED', ('GOOGLE_MAPS_ROUTES_API_KEY',)),
    ):
        if os.environ.get(name, '').lower() == 'true' and any(not os.environ.get(f, '').strip() for f in fields):
            raise ValueError('Enabled provider configuration is incomplete: '+name)
    browser = os.environ.get('GOOGLE_MAPS_BROWSER_API_KEY', '').strip()
    server = os.environ.get('GOOGLE_MAPS_ROUTES_API_KEY', '').strip()
    if browser and server and browser == server:
        raise ValueError('Browser and server Google credentials must be separate')
    return path.resolve()


def alembic_config():
    config = Config(str(ROOT/'alembic.ini'))
    config.set_main_option('script_location', str(ROOT/'migrations'))
    return config


def check_database(path, require_current=True):
    if not path.is_file():
        raise ValueError('Database absent; initialize a NEW synthetic database explicitly')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as connection:
        if connection.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('Database integrity check failed')
        if connection.execute('PRAGMA foreign_key_check').fetchall():
            raise ValueError('Database foreign-key check failed')
        heads = {r[0] for r in connection.execute('SELECT version_num FROM alembic_version')}
        scripts=ScriptDirectory.from_config(alembic_config())
        known={revision.revision for revision in scripts.walk_revisions()}
        if not heads or len(heads)!=1 or not heads<=known:
            raise ValueError('Unknown database revision')
        if require_current and heads != set(scripts.get_heads()):
            raise ValueError('Database is not at current head; no automatic migration of existing data')
    if os.name == 'posix':
        if path.stat().st_mode & 0o077 or path.parent.stat().st_mode & 0o077:
            raise ValueError('Private database requires file 600 and parent directory 700')


def initialize_new(path):
    os.umask(0o077)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name == 'posix' and path.parent.stat().st_mode & 0o077:
        raise ValueError('Private database parent must have permissions 700')
    # Exclusive creation, including refusal of an empty existing database.
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    try:command.upgrade(alembic_config(), 'head')
    except Exception:raise ValueError('Database initialization failed; existing file retained for investigation') from None
    check_database(path)


def initialize_first_start(path):
    """One automatic attempt per DB path; a lost DB must not be recreated."""
    os.umask(0o077)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name == 'posix' and path.parent.stat().st_mode & 0o077:
        raise ValueError('Private database parent must have permissions 700')
    marker=path.with_name(path.name+'.bootstrap-started')
    # Keep this exclusive marker on failure too. No automatic retry/reset.
    descriptor=os.open(marker,os.O_CREAT | os.O_EXCL | os.O_WRONLY,0o600)
    os.close(descriptor)
    initialize_new(path)


def copy_database(source, output):
    source, output = Path(source), Path(output)
    if not source.is_absolute() or not output.is_absolute() or source.is_symlink() or output.is_symlink():
        raise ValueError('Use absolute private file paths without symlinks')
    source, output = source.resolve(), output.resolve()
    if source.is_relative_to(ROOT.resolve()) or output.is_relative_to(ROOT.resolve()) or output == source:
        raise ValueError('Backup/restore copy requires a separate absolute private destination')
    # Backups must work before upgrading an older *known* schema. Startup still
    # requires the current head; copy never migrates or stamps its source.
    check_database(source,require_current=False)
    os.umask(0o077)
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name == 'posix' and output.parent.stat().st_mode & 0o077:
        raise ValueError('Backup parent must have permissions 700')
    descriptor = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro', uri=True)) as old:
        with closing(sqlite3.connect(output)) as new:
            old.backup(new)
    check_database(output,require_current=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('check')
    commands.add_parser('init-db')
    start = commands.add_parser('start')
    start.add_argument('--initialize-new-database', action='store_true')
    copy = commands.add_parser('copy-db')
    copy.add_argument('--source', required=True, type=Path)
    copy.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    try:
        os.umask(0o077)
        path = configuration()
        if args.action == 'init-db':
            initialize_new(path)
        elif args.action == 'copy-db':
            copy_database(args.source, args.output)
        else:
            if args.action == 'start' and args.initialize_new_database and not path.exists():
                initialize_first_start(path)
            check_database(path)
        if args.action == 'start':
            os.environ['HEALINGPATH_ENVIRONMENT']='production'
            if not (ROOT/'build'/'public'/'HealingPath_Prototype.html').is_file():
                raise ValueError('Build the approved public assets before starting')
            port = int(os.environ.get('PORT', '10000'))
            if not 1 <= port <= 65535:
                raise ValueError('Invalid PORT')
            os.chdir(ROOT)
            os.execv(sys.executable, [sys.executable, '-m', 'uvicorn', 'healingpath.deployment:app',
                '--host', '0.0.0.0', '--port', str(port), '--workers', '1',
                # Dedicated ASGI ingress policy needs the untouched socket peer.
                '--no-proxy-headers', '--no-access-log', '--limit-concurrency','32'])
        print('Deployment operation passed; no credentials or participant records printed.')
    except (ValueError, OSError, sqlite3.Error):
        # Do not echo URLs, paths, environment values or raw DB exceptions.
        parser.exit(1, 'Deployment operation refused. Check configuration, private paths/permissions and schema head; existing data was not upgraded.\n')


if __name__ == '__main__':
    main()
