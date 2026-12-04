#!/usr/bin/env python3
"""Check, apply or reset the campus registration SQL with runner-local organization keys.
`backup` and `restore` take or restore a database + AX store snapshot instead (campus_db_snapshot.py).

The organization key and name files never enter Git or the workflow log. They are read on the
self-hosted campus runner, passed to one-off Jobs and reported only as counts. `apply` first
re-runs the read-only check, then a single Job dumps the database to the team S3 bucket,
verifies the archive and only then runs be/cellsure/db/seed/campus_registration.sql.
`reset` does the same, but first clears ledgers, cycles and every upload-derived row inside the seed's own
transaction (infra/scripts/sql/campus_cycle_reset.sql), so the seed registers 2026-01..12 as NOT_OPENED again.
"""
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import NamedTuple, Optional

import campus_db_snapshot as snapshot
from campus_db_preflight import POSTGRES_IMAGE, checked
from deploy_campus import COMMIT_PATTERN, REPOSITORY, load_config

AWS_CLI_IMAGE = 'docker.io/amazon/aws-cli:2.27.50@sha256:48c3d4212e2f5b0e24bdc6af7708f9412ce65425a79575e0f78b8f8c0dcd70ab'
ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / 'be/cellsure/db/seed/campus_registration.sql'
RESET = ROOT / 'infra/scripts/sql/campus_cycle_reset.sql'
# reset이 남기는 표. 나머지 표는 모두 RESET의 TRUNCATE에 있어야 한다(시험이 마이그레이션과 대조한다).
RESET_KEEPS = frozenset({
    'organizations', 'app_users', 'organization_members', 'templates', 'template_revisions', 'reference_codes',
    'gap_policies', 'audit_events', 'mobile_login_codes', 'mobile_sessions', 'mobile_devices',
})
LAYOUTS = ROOT / 'be/cellsure/src/main/resources/template-layouts'
KEYS_FILE = 'S02_org-keys.psql'
NAMES_FILE = 'org-names.psql'
SLOTS = ('a', 'b', 'c', 'd', 'e')
PLACEHOLDERS = tuple(f'ORG-{slot.upper()}' for slot in SLOTS)
CONFIRMATION = 'apply-campus-registration'
RESET_CONFIRMATION = 'reset-campus-cycles-2026'
CONFIRMATIONS = {'apply': CONFIRMATION, 'reset': RESET_CONFIRMATION}
SEED_BEGIN = re.compile(r'^BEGIN;\n', re.M)
KEY_PATTERN = r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}'
WAIT_ROUNDS = 5
COUNTS = ('orgs', 'file_keys', 'placeholders', 'planner', 'ledgers', 'cycles', 'targets')

CONNECT = r"""
case "$RDS_JDBC_URL" in
  jdbc:postgresql://*) uri=${RDS_JDBC_URL#jdbc:} ;;
  *) echo 'invalid_connection_format'; exit 1 ;;
esac
case "$uri" in
  *@*|*\#*|*[[:space:]]*) echo 'invalid_connection_format'; exit 1 ;;
esac
planner=${CELLSURE_INITIAL_PLANNER_EMAILS%%,*}
set -- -X -qAt --set=ON_ERROR_STOP=1 --dbname="$uri" -v planner_email="$planner" \
  -v org_a="$ORG_A" -v org_b="$ORG_B" -v org_c="$ORG_C" -v org_d="$ORG_D" -v org_e="$ORG_E"
"""
CHECK_SQL = r"""
BEGIN READ ONLY;
SELECT 'orgs|' || count(*) FROM organizations;
SELECT 'file_keys|' || count(*) FROM organizations
 WHERE organization_key IN (:'org_a', :'org_b', :'org_c', :'org_d', :'org_e');
SELECT 'placeholders|' || count(*) FROM organizations
 WHERE organization_key IN ('ORG-A', 'ORG-B', 'ORG-C', 'ORG-D', 'ORG-E');
SELECT 'planner|' || count(*) FROM app_users
 WHERE lower(app_user_email) = lower(btrim(:'planner_email')) AND app_user_role = 'PLANNER' AND app_user_active;
SELECT 'ledgers|' || count(*) FROM ledgers WHERE ledger_planning_year = 2026;
SELECT 'cycles|' || count(*) FROM collection_cycles WHERE collection_cycle_planning_year = 2026;
SELECT 'targets|' || count(*) FROM cycle_targets t
  JOIN collection_cycles c ON c.collection_cycle_id = t.collection_cycle_id
 WHERE c.collection_cycle_planning_year = 2026;
COMMIT;
"""
CHECK = CONNECT + 'export PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=10000"\n' + \
    "psql \"$@\" 2>/dev/null <<'SQL' || { echo 'query_failed'; exit 1; }\n" + CHECK_SQL + 'SQL\n'
DUMP = CONNECT + r"""
export PGOPTIONS="-c default_transaction_read_only=on"
pg_dump -Fc --no-owner --no-acl --lock-wait-timeout=5s --file=/work/campus.dump "$uri" 2>/dev/null \
  || { echo 'dump_failed'; exit 1; }
pg_restore --list /work/campus.dump >/dev/null 2>&1 || { echo 'dump_unreadable'; exit 1; }
echo "dump|$(wc -c < /work/campus.dump | tr -d ' ')|$(sha256sum /work/campus.dump | cut -d' ' -f1)"
"""
UPLOAD = r"""
key="db-backups/campus-registration-$RUN_ID.dump"
aws s3 cp /work/campus.dump "s3://$S3_BUCKET/$key" --sse AES256 --only-show-errors >/dev/null 2>&1 \
  || { echo 'upload_failed'; exit 1; }
size=$(aws s3api head-object --bucket "$S3_BUCKET" --key "$key" --query ContentLength --output text 2>/dev/null) \
  || { echo 'upload_unverified'; exit 1; }
[ "$size" = "$(wc -c < /work/campus.dump | tr -d ' ')" ] || { echo 'upload_size_mismatch'; exit 1; }
echo "backup|$key|$size"
"""
APPLY = CONNECT + r"""
printf '%s' "$SEED_SQL" > /work/seed.sql
psql "$@" -v layout="$LAYOUT_1" -v layout2="$LAYOUT_2" -v layout3="$LAYOUT_3" \
  -v org_a_name="$ORG_A_NAME" -v org_b_name="$ORG_B_NAME" -v org_c_name="$ORG_C_NAME" \
  -v org_d_name="$ORG_D_NAME" -v org_e_name="$ORG_E_NAME" -f /work/seed.sql >/dev/null 2>&1 \
  || { echo 'apply_failed'; exit 1; }
psql "$@" 2>/dev/null <<'SQL' || { echo 'query_failed'; exit 1; }
""" + CHECK_SQL + 'SQL\n'
FAILURES = {
    'invalid_connection_format': 'Unsupported JDBC connection format.',
    'query_failed': 'PostgreSQL connection or read-only SQL failed.',
    'dump_failed': 'pg_dump failed; nothing was applied.',
    'dump_unreadable': 'The dump could not be listed by pg_restore; nothing was applied.',
    'upload_failed': 'S3 backup upload failed; nothing was applied.',
    'upload_unverified': 'S3 backup could not be verified; nothing was applied.',
    'upload_size_mismatch': 'S3 backup size differs from the dump; nothing was applied.',
    'apply_failed': 'Registration SQL failed and was rolled back (single transaction, including any reset).',
}


def read_assignments(path, suffix, pattern):
    """Read `\\set org_<slot><suffix> <value>` lines. Values are returned but never printed."""
    values = {}
    for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        if not line.strip():
            continue
        match = re.fullmatch(rf'\\set org_([a-e]){re.escape(suffix)} ({pattern})', line.strip())
        if not match or match[1] in values:
            raise ValueError(f'{path.name} line {number} is not a single `\\set org_<a-e>{suffix}` assignment.')
        values[match[1]] = match[2]
    return values


def load_inputs(directory):
    keys = read_assignments(directory / KEYS_FILE, '', KEY_PATTERN)
    if set(keys) != set(SLOTS):
        raise ValueError(f'{KEYS_FILE} must set org_a to org_e exactly once.')
    if len(set(keys.values())) != len(SLOTS) or set(keys.values()) & set(PLACEHOLDERS):
        raise ValueError(f'{KEYS_FILE} must hold five distinct non-placeholder keys.')
    names_path = directory / NAMES_FILE
    names = {}
    if names_path.exists():
        quoted = read_assignments(names_path, '_name', r"'[^'\n]{1,100}'")
        names = {slot: value[1:-1].strip() for slot, value in quoted.items()}
        if any(not value for value in names.values()):
            raise ValueError(f'{NAMES_FILE} has an empty organization name.')
    return keys, names


def reset_seed(seed, reset):
    """Put the reset statements right after the seed's single top-level `BEGIN;` so both share one transaction."""
    if len(SEED_BEGIN.findall(seed)) != 1:
        raise ValueError('The registration SQL must open exactly one top-level transaction for reset.')
    head, tail = SEED_BEGIN.split(seed)
    return f'{head}BEGIN;\n{reset.rstrip()}\n{tail}'


def container(name, image, script, env, resources=None):
    return {
        'name': name, 'image': image, 'command': ['/bin/sh', '-ec', script], 'env': env,
        'volumeMounts': [{'name': 'work', 'mountPath': '/work'}],
        'resources': resources or {
            'requests': {'cpu': '50m', 'memory': '64Mi'}, 'limits': {'cpu': '500m', 'memory': '256Mi'},
        },
        'securityContext': {
            'allowPrivilegeEscalation': False, 'readOnlyRootFilesystem': True,
            'capabilities': {'drop': ['ALL']},
        },
    }


def database_env(keys):
    references = (('RDS_JDBC_URL', 'rds-credentials', 'SPRING_DATASOURCE_URL'),
                  ('PGUSER', 'rds-credentials', 'SPRING_DATASOURCE_USERNAME'),
                  ('PGPASSWORD', 'rds-credentials', 'SPRING_DATASOURCE_PASSWORD'),
                  ('CELLSURE_INITIAL_PLANNER_EMAILS', 'cellsure-google-oauth', 'CELLSURE_INITIAL_PLANNER_EMAILS'))
    return [
        {'name': variable, 'valueFrom': {'secretKeyRef': {'name': secret, 'key': key}}}
        for variable, secret, key in references
    ] + [
        {'name': 'PGSSLMODE', 'value': 'require'}, {'name': 'PGCONNECT_TIMEOUT', 'value': '5'},
        {'name': 'HOME', 'value': '/work'},
    ] + [{'name': f'ORG_{slot.upper()}', 'value': keys[slot]} for slot in SLOTS]


def literal(value):
    """Kubernetes turns `$$` into `$` and `$(NAME)` into another variable in env values. Doubling every `$`
    makes the container see the text as written (the seed's `DO $$` blocks broke without it)."""
    return value.replace('$', '$$')


class ApplyInputs(NamedTuple):
    """What the apply/reset Job needs beyond the database keys."""
    names: Optional[dict] = None
    run_id: str = ''
    seed_sql: str = ''
    layouts: tuple = ('', '', '')


def pod_spec():
    return {
        'restartPolicy': 'Never', 'automountServiceAccountToken': False,
        'securityContext': {'runAsNonRoot': True, 'runAsUser': 65534, 'runAsGroup': 65534,
                            'fsGroup': 65534, 'seccompProfile': {'type': 'RuntimeDefault'}},
        'volumes': [{'name': 'work', 'emptyDir': {'sizeLimit': '512Mi'}}],
    }


def apply_pod_parts(env, inputs):
    names = inputs.names or {}
    apply_env = env + [
        {'name': 'SEED_SQL', 'value': literal(inputs.seed_sql)},
        *({'name': f'LAYOUT_{index}', 'value': literal(layout)} for index, layout in enumerate(inputs.layouts, 1)),
        *({'name': f'ORG_{slot.upper()}_NAME', 'value': literal(names.get(slot, ''))} for slot in SLOTS),
    ]
    s3 = [{'name': variable, 'valueFrom': {'configMapKeyRef': {'name': 's3-config', 'key': variable}}}
          for variable in ('S3_BUCKET', 'AWS_REGION')]
    init_containers = [
        container('dump', POSTGRES_IMAGE, DUMP, env),
        container('upload', AWS_CLI_IMAGE, UPLOAD,
                  s3 + [{'name': 'RUN_ID', 'value': inputs.run_id}, {'name': 'HOME', 'value': '/work'}]),
    ]
    return init_containers, [container('apply', POSTGRES_IMAGE, APPLY, apply_env)]


def job_manifest(namespace, name, mode, keys, apply_inputs=None):
    env = database_env(keys)
    pod = pod_spec()
    if mode == 'check':
        pod['containers'] = [container('check', POSTGRES_IMAGE, CHECK, env)]
    elif mode in ('apply', 'reset'):
        pod['serviceAccountName'] = 's3-access'
        pod['initContainers'], pod['containers'] = apply_pod_parts(env, apply_inputs or ApplyInputs())
    else:
        raise ValueError('mode must be check, apply or reset.')
    return {
        'apiVersion': 'batch/v1', 'kind': 'Job',
        'metadata': {'namespace': namespace, 'name': name},
        'spec': {'backoffLimit': 0, 'activeDeadlineSeconds': 600, 'ttlSecondsAfterFinished': 300,
                 'template': {'spec': pod}},
    }


def counts(output):
    rows = dict(row.split('|', 1) for row in output.splitlines() if '|' in row)
    if set(rows) & set(COUNTS) != set(COUNTS) or not all(rows[key].isdigit() for key in COUNTS):
        raise RuntimeError('Unexpected check result format. Raw Job logs omitted.')
    return {key: int(rows[key]) for key in COUNTS}


def apply_blocker(result):
    """Return why apply must not run, or None. Other keys would make the seed add five more organizations."""
    other = result['orgs'] - result['file_keys'] - result['placeholders']
    if result['planner'] != 1:
        return 'The first planner account (CELLSURE_INITIAL_PLANNER_EMAILS) is not exactly one active PLANNER.'
    if other:
        return f'{other} organization(s) use keys that are neither the file keys nor placeholders.'
    if result['file_keys'] and result['placeholders'] and result['file_keys'] + result['placeholders'] > len(SLOTS):
        return 'Placeholder and file-key organizations overlap; check them manually.'
    return None


def report(title, result, extra=()):
    lines = [f'### {title}', ''] + [f'- `{key}`: {result[key]}' for key in COUNTS]
    other = result['orgs'] - result['file_keys'] - result['placeholders']
    lines.append(f'- `other_keys`: {other}')
    return '\n'.join([*lines, *extra]) + '\n'


def wait_complete(kubectl, name, rounds=WAIT_ROUNDS):
    """`checked` stops a command after 120 s, so wait in short rounds; stop early once the Job failed."""
    for _ in range(rounds):
        try:
            kubectl('wait', '--for=condition=complete', f'job/{name}', '--timeout=100s', stage='Job')
            return
        except RuntimeError:
            failed = kubectl('get', f'job/{name}', '-o', 'jsonpath={.status.failed}', stage='Job status')
            if failed and failed != '0':
                raise
    raise RuntimeError('Job did not complete in time.')


def run_job(namespace, manifest, containers, rounds=WAIT_ROUNDS, failures=None):
    name = manifest['metadata']['name']
    failures = failures or FAILURES

    def kubectl(*args, **options):
        return checked('kubectl', '-n', namespace, *args, **options)

    payload = json.dumps(manifest)
    kubectl('create', '--dry-run=server', '-f', '-', input=payload, stage='Job admission dry run')
    kubectl('create', '-f', '-', input=payload, stage='Create Job')
    try:
        wait_complete(kubectl, name, rounds)
    except RuntimeError:
        for part in containers:
            last = ''
            try:
                last = kubectl('logs', f'job/{name}', '-c', part, stage='Inspect failed Job').splitlines()[-1:]
                last = last[0] if last else ''
            except RuntimeError:
                pass  # The container may not have started.
            if last in failures:
                raise RuntimeError(failures[last]) from None
        raise RuntimeError('Job did not complete. Raw Job logs omitted.') from None
    return {part: kubectl('logs', f'job/{name}', '-c', part, stage=f'Read {part} result') for part in containers}


def backup_evidence(dump, upload):
    dump_match = re.fullmatch(r'dump\|([0-9]+)\|([0-9a-f]{64})', dump.strip())
    upload_match = re.fullmatch(r'backup\|(db-backups/campus-registration-[0-9-]+\.dump)\|([0-9]+)', upload.strip())
    if not dump_match or not upload_match or dump_match[1] != upload_match[2]:
        raise RuntimeError('Unexpected backup result format. Raw Job logs omitted.')
    return [f'- Backup: S3 `{upload_match[1]}` ({dump_match[1]} bytes, SHA-256 `{dump_match[2]}`), pg_restore --list OK']


def check_run_context():
    """Validate the workflow event, inputs and checkout. Returns (mode, label, source_key, identity)."""
    if tuple(os.environ.get(key) for key in ('GITHUB_REPOSITORY', 'GITHUB_EVENT_NAME', 'GITHUB_REF')) != (
        REPOSITORY, 'workflow_dispatch', 'refs/heads/main',
    ):
        raise RuntimeError('Campus registration requires a manual main run in the registered repository.')
    mode = os.environ.get('REGISTRATION_MODE', '')
    confirmations = {**CONFIRMATIONS, **snapshot.CONFIRMATIONS}
    if mode in confirmations and os.environ.get('REGISTRATION_CONFIRM') != confirmations[mode]:
        raise RuntimeError(f'{mode} requires the confirmation input `{confirmations[mode]}`.')
    label, source_key = os.environ.get('SNAPSHOT_LABEL', ''), os.environ.get('SNAPSHOT_KEY', '')
    if mode == 'backup':
        snapshot.snapshot_key(label, '0-0')
    elif mode == 'restore':
        snapshot.require_restore_key(source_key)
    sha = os.environ['GITHUB_SHA']
    if not re.fullmatch(COMMIT_PATTERN, sha) or checked('git', 'rev-parse', 'HEAD', stage='Source revision') != sha:
        raise RuntimeError('Checkout SHA differs from the run SHA.')
    identity = '-'.join(os.environ[key] for key in ('GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT'))
    if not re.fullmatch(r'[0-9]{1,20}-[0-9]{1,6}', identity):
        raise RuntimeError('Invalid workflow run identity.')
    return mode, label, source_key, identity


def verified_namespace(config):
    account = checked('aws', 'sts', 'get-caller-identity', '--query', 'Account', '--output', 'text',
                      '--region', config['region'], stage='AWS caller identity')
    if account != config['awsAccountId']:
        raise RuntimeError('AWS caller account differs from the campus configuration.')
    return config['namespace']


def write_summary(summary):
    with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as handle:
        handle.write(summary)
    print(summary)


def run_snapshot(mode, namespace, identity, label, source_key):
    def snapshot_job(namespace_, manifest, containers, rounds):
        return run_job(namespace_, manifest, containers, rounds, snapshot.FAILURES)
    return snapshot.run(mode, namespace, identity, label, source_key, snapshot_job)


def apply_registration(namespace, mode, identity, keys, names):
    """Run the backup-then-apply Job and return the Markdown report of the counts afterwards."""
    layouts = tuple((LAYOUTS / f'attachment{index}.json').read_text(encoding='utf-8') for index in (1, 2, 3))
    seed = SEED.read_text(encoding='utf-8')
    if mode == 'reset':
        seed = reset_seed(seed, RESET.read_text(encoding='utf-8'))
    apply = job_manifest(namespace, f'cellsure-db-reg-{mode}-{identity}', mode, keys,
                         ApplyInputs(names, identity, seed, layouts))
    logs = run_job(namespace, apply, ['dump', 'upload', 'apply'])
    return report(f'Campus registration {mode} result (after)', counts(logs['apply']),
                  backup_evidence(logs['dump'], logs['upload']))


def run_registration(namespace, mode, identity, keys, names):
    """Check the database, then apply when the mode asks for it. Returns (summary, blocker)."""
    check = job_manifest(namespace, f'cellsure-db-reg-check-{identity}', 'check', keys)
    before = counts(run_job(namespace, check, ['check'])['check'])
    summary = report('Campus registration check (before)', before,
                     [f'- Organization name file: {"used" if names else "not used"}'])
    blocker = apply_blocker(before)
    if blocker:
        summary += f'\n**Apply blocked:** {blocker}\n'
    if mode in CONFIRMATIONS and not blocker:
        summary += '\n' + apply_registration(namespace, mode, identity, keys, names)
    return summary, blocker


def main():
    try:
        mode, label, source_key, identity = check_run_context()
        if mode not in snapshot.CONFIRMATIONS:
            keys, names = load_inputs(Path(os.environ.get('CELLSURE_LOCAL_KEYS_DIR') or Path.home() / 'cellsure-local-keys'))
        config = load_config(os.environ['CAMPUS_DEPLOY_CONFIG'])
        namespace = verified_namespace(config)
        with tempfile.TemporaryDirectory(prefix='cellsure-db-registration-') as directory:
            os.environ['KUBECONFIG'] = str(Path(directory) / 'kubeconfig')
            checked('aws', 'eks', 'update-kubeconfig', '--name', config['eksCluster'], '--region', config['region'],
                    stage='Campus EKS context')
            if mode in snapshot.CONFIRMATIONS:
                write_summary(run_snapshot(mode, namespace, identity, label, source_key))
                return 0
            summary, blocker = run_registration(namespace, mode, identity, keys, names)
        write_summary(summary)
        if blocker and mode in CONFIRMATIONS:
            raise RuntimeError(blocker)
    except (KeyError, ValueError, RuntimeError, OSError) as error:
        detail = str(error) if type(error) in (RuntimeError, ValueError) else 'Configuration or local runtime could not be read.'
        print(f'Campus registration: {detail}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
