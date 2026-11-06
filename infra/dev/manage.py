#!/usr/bin/env python3
"""Local-only PostgreSQL lifecycle; no cloud, kubeconfig or real data access."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ENV = HERE / '.env'
PASSWORD = HERE / '.secrets/postgres_password'


def init():
    if not ENV.exists():
        with ENV.open('x') as f:
            f.write((HERE / '.env.example').read_text())
        ENV.chmod(0o600)
    PASSWORD.parent.mkdir(mode=0o700, exist_ok=True)
    if not PASSWORD.exists():
        fd = os.open(PASSWORD, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(secrets.token_urlsafe(32) + '\n')
    if PASSWORD.stat().st_mode & 0o077:
        raise RuntimeError('Password file permissions must be 600; chmod it before continuing.')
    print('Local config ready. Existing config/password preserved; no secret printed.')


def command(project='cellsure-dev'):
    if not ENV.exists() or not PASSWORD.exists():
        raise RuntimeError('Run: python3 infra/dev/manage.py init')
    return ['docker', 'compose', '--env-file', str(ENV), '-f', str(HERE / 'compose.yaml'), '-p', project]


def run(args, *, project='cellsure-dev', input=None, stdout=None, capture=False, env=None):
    return subprocess.run(command(project) + args, input=input, stdout=stdout,
                          capture_output=capture, check=True, env=env).stdout


def sql(statement, *, project, database=None):
    # Password is read inside the container, never interpolated into argv/output.
    shell = ('export PGPASSWORD="$(cat "$POSTGRES_PASSWORD_FILE")"; '
             'exec psql -X -h 127.0.0.1 -U "$POSTGRES_USER" '
             '-d "${1:-$POSTGRES_DB}" -v ON_ERROR_STOP=1 -At')
    args = ['exec', '-T', 'db', 'sh', '-eu', '-c', shell, 'db-client']
    if database:
        args.append(database)
    return run(args, project=project, input=statement.encode(), capture=True).decode().strip()


def dump(project, target):
    # Exclusive creation prevents silently overwriting an earlier backup.
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as f:
        run(['exec', '-T', 'db', 'sh', '-eu', '-c',
             'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc'],
            project=project, stdout=f)


def verify():
    """Disposable synthetic stack only; user's cellsure-dev volume is untouched."""
    project = 'cellsure-verify-' + uuid.uuid4().hex[:10]
    env = dict(os.environ, POSTGRES_PORT='0')
    checks = []
    try:
        run(['config', '--quiet'], project=project, env=env)
        run(['up', '-d', '--wait', '--wait-timeout', '120'], project=project, env=env)
        marker = uuid.uuid4().hex
        sql("CREATE TABLE infra_probe (marker text PRIMARY KEY); "
            f"INSERT INTO infra_probe VALUES ('{marker}');", project=project)
        assert sql('SELECT marker FROM infra_probe;', project=project) == marker
        checks.append('password_authenticated_tcp_query')
        run(['restart', 'db'], project=project, env=env)
        run(['up', '-d', '--wait', '--wait-timeout', '120'], project=project, env=env)
        assert sql('SELECT marker FROM infra_probe;', project=project) == marker
        checks.append('container_restart_persistence')
        run(['down', '--timeout', '30'], project=project, env=env)
        run(['up', '-d', '--wait', '--wait-timeout', '120'], project=project, env=env)
        assert sql('SELECT marker FROM infra_probe;', project=project) == marker
        checks.append('container_recreation_volume_persistence')
        with tempfile.TemporaryDirectory(prefix='cellsure-backup-') as temp:
            backup = Path(temp) / 'synthetic.dump'
            dump(project, backup)
            run(['exec', '-T', 'db', 'sh', '-eu', '-c',
                 'exec createdb -U "$POSTGRES_USER" cellsure_restore_check'], project=project)
            with backup.open('rb') as f:
                subprocess.run(command(project) + ['exec', '-T', 'db', 'sh', '-eu', '-c',
                    'exec pg_restore -U "$POSTGRES_USER" -d cellsure_restore_check '
                    '--no-owner --exit-on-error'], stdin=f, check=True)
            assert sql('SELECT marker FROM infra_probe;', project=project,
                       database='cellsure_restore_check') == marker
        checks.append('custom_dump_restore_into_separate_database')
        return {'checked_at': datetime.now(timezone.utc).isoformat(), 'checks': checks,
                'scope': 'disposable local Compose project; synthetic data only',
                'application_or_eks_tested': False}
    finally:
        # Only this invocation's disposable synthetic project is removed.
        run(['down', '--volumes', '--timeout', '30'], project=project, env=env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['init', 'config', 'up', 'down', 'status', 'verify', 'backup'])
    parser.add_argument('--report', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.action == 'init':
        init()
    elif args.action == 'config':
        run(['config', '--quiet'])
        print('Compose configuration valid (values not printed).')
    elif args.action == 'up':
        run(['up', '-d', '--wait', '--wait-timeout', '120'])
    elif args.action == 'down':
        run(['down', '--timeout', '30'])  # Keep development data volume.
    elif args.action == 'status':
        run(['ps'])
    elif args.action == 'backup':
        if not args.output or args.output.suffix != '.dump':
            parser.error('backup requires --output /local/path/name.dump')
        dump('cellsure-dev', args.output)
        print('Local backup created with owner-only permissions.')
    else:
        result = verify()
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
