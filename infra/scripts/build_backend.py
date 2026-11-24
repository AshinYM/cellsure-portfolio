#!/usr/bin/env python3
"""Build a Java 21 / Gradle Spring Boot project, then its minimal runtime image."""
import argparse
from contextlib import contextmanager, nullcontext
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / 'be/cellsure'
VALIDATION_RESULTS = Path('ai-data/measure_results')
TEST_POSTGRES_IMAGE = (
    'postgres:17.11-bookworm@sha256:665dc7b37ac52a17e298511414c21d23ffa4e6a6ef6225b3e5d59c7afb35e994'
)
TEST_DB_NAME = 'cellsure_ci'
TEST_DB_USER = 'cellsure_ci'
TEST_DB_PASSWORD = 'cellsure_ci_only'


@contextmanager
def test_postgres():
    name = f'cellsure-ci-postgres-{uuid4().hex}'
    try:
        subprocess.run([
            'docker', 'run', '--detach', '--rm', '--name', name,
            '--publish', '127.0.0.1::5432',
            '--env', f'POSTGRES_DB={TEST_DB_NAME}',
            '--env', f'POSTGRES_USER={TEST_DB_USER}',
            '--env', f'POSTGRES_PASSWORD={TEST_DB_PASSWORD}',
            '--health-cmd', f'pg_isready -h 127.0.0.1 -U {TEST_DB_USER} -d {TEST_DB_NAME}',
            '--health-interval', '1s', '--health-timeout', '2s', '--health-retries', '45',
            TEST_POSTGRES_IMAGE,
        ], check=True, capture_output=True, text=True)
        for _ in range(60):
            state = subprocess.run(
                ['docker', 'inspect', '--format', '{{.State.Health.Status}}', name],
                check=True, capture_output=True, text=True,
            ).stdout.strip()
            if state == 'healthy':
                break
            if state != 'starting':
                raise RuntimeError(f'Test PostgreSQL wait failed with health status: {state}.')
            time.sleep(1)
        else:
            raise RuntimeError('Test PostgreSQL was not ready within 60 seconds.')
        address = subprocess.run(
            ['docker', 'port', name, '5432/tcp'],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        endpoint = re.fullmatch(r'127\.0\.0\.1:(\d+)', address)
        if not endpoint:
            raise RuntimeError('Test PostgreSQL did not bind to a local IPv4 port.')
        yield {**os.environ, 'DB_HOST': '127.0.0.1', 'DB_PORT': endpoint[1],
               'DB_NAME': TEST_DB_NAME, 'DB_USERNAME': TEST_DB_USER,
               'DB_PASSWORD': TEST_DB_PASSWORD}
    except subprocess.CalledProcessError as error:
        if isinstance(error.cmd, list) and error.cmd[0] == 'docker':
            raise RuntimeError(f'Test PostgreSQL docker {error.cmd[1]} failed: {error.stderr.strip()}') from None
        raise
    finally:
        cleanup = subprocess.run(['docker', 'rm', '-f', name], capture_output=True, text=True)
        if cleanup.returncode and 'No such container' not in cleanup.stderr:
            print(f'Could not remove test PostgreSQL container {name}.', file=sys.stderr)


def stage_validation_results(context):
    """Package the tracked, reviewed JSON summaries consumed by API-QA-01."""
    tracked = subprocess.run(
        ['git', 'ls-files', '-z', '--', VALIDATION_RESULTS.as_posix()],
        cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout.split('\0')
    reports = [Path(name) for name in tracked if name.endswith('.json')]
    if not reports:
        raise RuntimeError(f'No tracked validation report JSON found under {VALIDATION_RESULTS}.')
    for report in reports:
        source = ROOT / report
        if not source.is_file() or source.is_symlink() or not source.resolve().is_relative_to(ROOT / VALIDATION_RESULTS):
            raise RuntimeError(f'Tracked validation report is not a regular file: {report}.')
        destination = context / 'validation-results' / report.relative_to(VALIDATION_RESULTS)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag', default='cellsure-backend:local')
    parser.add_argument('--platform', default='linux/amd64')
    parser.add_argument('--with-test-postgres', action='store_true',
                        help='Run Gradle against a disposable local PostgreSQL container')
    args = parser.parse_args()
    if not re.fullmatch(r'[a-z0-9][a-z0-9._/:-]*', args.tag):
        parser.error('Invalid local image tag')
    required = ['gradlew', 'gradle/wrapper/gradle-wrapper.properties', 'gradle/wrapper/gradle-wrapper.jar']
    missing = [p for p in required if not (BACKEND / p).is_file()]
    if not any((BACKEND / f).is_file() for f in ['build.gradle', 'build.gradle.kts']):
        missing.append('build.gradle or build.gradle.kts')
    if missing:
        parser.error('Backend project not ready; required in be/cellsure/: ' + ', '.join(missing))
    version = subprocess.run(['java', '-version'], capture_output=True, text=True, check=True)
    if not re.search(r'version "21(?:\.|"|\+)', version.stderr + version.stdout):
        parser.error('Select JDK 21 via JAVA_HOME/PATH before building.')
    database = test_postgres() if args.with_test_postgres else nullcontext(None)
    with database as db_env:
        subprocess.run(['bash', './gradlew', '--no-daemon', 'clean', 'test', 'bootJar'],
                       cwd=BACKEND, check=True, env=db_env)
    jars = [p for p in (BACKEND / 'build/libs').glob('*.jar') if not p.name.endswith('-plain.jar')]
    if len(jars) != 1:
        parser.error('Expected one executable bootJar under be/cellsure/build/libs; found ' + str(len(jars)))
    with tempfile.TemporaryDirectory(prefix='cellsure-backend-image-') as temp:
        context = Path(temp)
        shutil.copyfile(jars[0], context / 'app.jar')
        stage_validation_results(context)
        subprocess.run(['docker', 'build', '--file', str(ROOT / 'infra/containers/backend.Dockerfile'),
                        '--platform', args.platform, '--tag', args.tag, str(context)], check=True)
    print('Gradle test/bootJar and local image build completed. No image pushed.')


if __name__ == '__main__':
    main()
