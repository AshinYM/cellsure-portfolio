#!/usr/bin/env python3
"""Check campus Job access and read only PostgreSQL and Flyway versions."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from deploy_campus import COMMIT_PATTERN, REPOSITORY, load_config

POSTGRES_IMAGE = 'docker.io/library/postgres:18.7-alpine@sha256:0115267ab5a509022df9319c77be365cef335adb71556c75f60f5360ee247e71'
JOB_ACCESS = (
    ('create', 'jobs.batch'), ('get', 'jobs.batch'),
    ('list', 'jobs.batch'), ('watch', 'jobs.batch'), ('list', 'pods'),
    ('get', 'pods', '--subresource=log'),
)
PROBE = r"""
case "$RDS_JDBC_URL" in
  jdbc:postgresql://*) uri=${RDS_JDBC_URL#jdbc:} ;;
  *) echo 'invalid_connection_format'; exit 1 ;;
esac
case "$uri" in
  *@*|*\#*|*[[:space:]]*) echo 'invalid_connection_format'; exit 1 ;;
  *\?*)
    case "${uri#*\?}" in
      sslmode=require|sslmode=verify-ca|sslmode=verify-full) ;;
      *) echo 'invalid_connection_parameters'; exit 1 ;;
    esac ;;
esac
if ! psql -X -qAt --set=ON_ERROR_STOP=1 --dbname="$uri" 2>/dev/null <<'SQL'
BEGIN READ ONLY;
SELECT 'postgresql|' || current_setting('server_version_num');
SELECT 'flyway|' || CASE WHEN version ~ '^[0-9][0-9._-]*$' THEN version ELSE 'invalid' END
       || '|' || CASE WHEN success THEN 'ok' ELSE 'failed' END
FROM public.flyway_schema_history
WHERE version IS NOT NULL
ORDER BY installed_rank;
COMMIT;
SQL
then
  echo 'read_only_query_failed'
  exit 1
fi
"""


def job_manifest(namespace, name):
    references = (('RDS_JDBC_URL', 'URL'), ('PGUSER', 'USERNAME'), ('PGPASSWORD', 'PASSWORD'))
    env = [
        {'name': variable, 'valueFrom': {'secretKeyRef': {
            'name': 'rds-credentials', 'key': f'SPRING_DATASOURCE_{field}',
        }}}
        for variable, field in references
    ] + [
        {'name': 'PGSSLMODE', 'value': 'require'},
        {'name': 'PGCONNECT_TIMEOUT', 'value': '5'},
        {'name': 'PGOPTIONS', 'value': '-c default_transaction_read_only=on -c statement_timeout=10000'},
    ]
    return {
        'apiVersion': 'batch/v1', 'kind': 'Job',
        'metadata': {'namespace': namespace, 'name': name},
        'spec': {
            'backoffLimit': 0, 'activeDeadlineSeconds': 80, 'ttlSecondsAfterFinished': 120,
            'template': {'spec': {
                'restartPolicy': 'Never', 'automountServiceAccountToken': False,
                'securityContext': {
                    'runAsNonRoot': True, 'runAsUser': 65534,
                    'seccompProfile': {'type': 'RuntimeDefault'},
                },
                'containers': [{
                    'name': 'psql', 'image': POSTGRES_IMAGE, 'command': ['/bin/sh', '-ec', PROBE],
                    'env': env,
                    'resources': {
                        'requests': {'cpu': '50m', 'memory': '64Mi'},
                        'limits': {'cpu': '200m', 'memory': '128Mi'},
                    },
                    'securityContext': {
                        'allowPrivilegeEscalation': False, 'readOnlyRootFilesystem': True,
                        'capabilities': {'drop': ['ALL']},
                    },
                }],
            }},
        },
    }


def checked(*args, stage, accepted_codes=(0,), **options):
    try:
        result = subprocess.run(args, text=True, capture_output=True, timeout=120, **options)
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError(f'{stage}: command could not complete.') from None
    if result.returncode not in accepted_codes:
        raise RuntimeError(f'{stage}: command failed.')
    return result.stdout.strip()


def pod_exec_access(namespace):
    report = []
    for verb in ('get', 'create'):
        status = 'unavailable'
        try:
            answer = checked('kubectl', '-n', namespace, '--request-timeout=10s',
                             'auth', 'can-i', verb, 'pods', '--subresource=exec',
                             stage='Check Pod exec access', accepted_codes=(0, 1))
            status = {'yes': 'allowed', 'no': 'denied'}.get(answer, status)
        except RuntimeError:
            pass  # Permission evidence is independent of the database result.
        report.append(f'- Pod exec RBAC `{verb}`: {status}')
    return '\n'.join(report)


def kubernetes_probe(namespace, name):
    def kubectl(*args, **options):
        return checked('kubectl', '-n', namespace, *args, **options)

    for access in JOB_ACCESS:
        kubectl('auth', 'can-i', *access, '--quiet', stage=f'Job preflight permission ({"/".join(access)})')

    manifest = json.dumps(job_manifest(namespace, name))
    kubectl('create', '--dry-run=server', '-f', '-', input=manifest, stage='Job admission dry run')
    kubectl('create', '-f', '-', input=manifest, stage='Create read-only Job')
    try:
        kubectl('wait', '--for=condition=complete', f'job/{name}', '--timeout=100s', stage='Read-only Job')
    except RuntimeError:
        outcome = kubectl('logs', f'job/{name}', stage='Inspect failed Job')
        known_failures = {
            'invalid_connection_format': 'Unsupported JDBC connection format.',
            'invalid_connection_parameters': 'Unsupported JDBC connection parameters.',
            'read_only_query_failed': 'PostgreSQL connection or read-only SQL failed.',
        }
        raise RuntimeError(known_failures.get(outcome.splitlines()[-1] if outcome else '', 'Read-only Job did not complete.')) from None
    # The namespace role can create Jobs. Kubernetes removes finished Jobs by TTL.
    return kubectl('logs', f'job/{name}', stage='Read preflight results')


def evidence(output):
    version, *migrations = output.splitlines() or ['']
    if not re.fullmatch(r'postgresql\|[0-9]{5,6}', version) or not migrations or any(
        not re.fullmatch(r'flyway\|[0-9][0-9._-]*\|(ok|failed)', row) for row in migrations
    ):
        raise RuntimeError('Unexpected result format. Raw Job logs omitted.')
    result = [f'- PostgreSQL server_version_num: `{version.split("|")[1]}`']
    for row in migrations:
        _, migration, status = row.split('|')
        result.append(f'- Flyway `{migration}`: {status}')
    return '\n'.join(result)


def main():
    try:
        if tuple(os.environ.get(key) for key in ('GITHUB_REPOSITORY', 'GITHUB_EVENT_NAME', 'GITHUB_REF')) != (
            REPOSITORY, 'workflow_dispatch', 'refs/heads/main',
        ):
            raise RuntimeError('The campus preflight requires a manual main run in the registered repository.')
        sha = os.environ['GITHUB_SHA']
        if not re.fullmatch(COMMIT_PATTERN, sha) or checked('git', 'rev-parse', 'HEAD', stage='Source revision') != sha:
            raise RuntimeError('Checkout SHA differs from the run SHA.')
        identity = '-'.join(os.environ[key] for key in ('GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT'))
        if not re.fullmatch(r'[0-9]{1,20}-[0-9]{1,6}', identity):
            raise RuntimeError('Invalid workflow run identity.')
        config = load_config(os.environ['CAMPUS_DEPLOY_CONFIG'])
        account = checked('aws', 'sts', 'get-caller-identity', '--query', 'Account', '--output', 'text',
                          '--region', config['region'], stage='AWS caller identity')
        if account != config['awsAccountId']:
            raise RuntimeError('AWS caller account differs from the campus configuration.')
        with tempfile.TemporaryDirectory(prefix='cellsure-db-preflight-') as directory:
            os.environ['KUBECONFIG'] = str(Path(directory) / 'kubeconfig')
            checked('aws', 'eks', 'update-kubeconfig', '--name', config['eksCluster'], '--region', config['region'],
                    stage='Campus EKS context')
            output = kubernetes_probe(config['namespace'], f'cellsure-db-preflight-{identity}')
            report = evidence(output) + '\n' + pod_exec_access(config['namespace'])
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as summary:
            summary.write(f'### CELL-148 / CELL-149 campus database preflight\n\n{report}\n')
        print(report)
        if any(row.endswith('|failed') for row in output.splitlines()):
            raise RuntimeError('A Flyway migration reports a failed state.')
    except (KeyError, ValueError, RuntimeError, OSError) as error:
        detail = str(error) if type(error) is RuntimeError else 'Configuration or local runtime could not be read.'
        print(f'Campus database preflight: {detail}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
