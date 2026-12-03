"""Back up or restore the campus database together with the AX task store (12/4 demo rehearsal).

`backup` stops AX, dumps PostgreSQL (pg_dump -Fc, read-only) and packs /app/var/ax.db* from the AX volume, then
uploads both to the team S3 bucket as db-backups/campus-snapshot-<label>-<run>.{dump,ax.tar}, and starts AX again.
`restore` stops the backend and AX, backs up the current state as label `pre-restore`, restores the chosen dump with
pg_restore --clean --if-exists --single-transaction, replaces only ax.db* (audit.db, gateway.jsonl, departments.json
and the pseudonym list stay), then starts the backend and AX again with their recorded replica counts.
Called from campus_db_registration.py so it shares the campus runner, credentials and Job runner.
"""
from contextlib import contextmanager
import json
import re

from campus_db_preflight import POSTGRES_IMAGE, checked

AWS_CLI_IMAGE = 'docker.io/amazon/aws-cli:2.27.50@sha256:48c3d4212e2f5b0e24bdc6af7708f9412ce65425a79575e0f78b8f8c0dcd70ab'
CONFIRMATIONS = {'backup': 'backup-campus-snapshot', 'restore': 'restore-campus-snapshot'}
BACKEND = 'cellsure-backend'
AX = 'cellsure-ax'
AX_VOLUME = 'cellsure-ax-var'
AX_USER = 10001  # AX runs as 10001 with fsGroup 10001; using the same ids keeps the volume's ownership unchanged.
PRE_RESTORE_LABEL = 'pre-restore'
LABEL_PATTERN = r'[a-z0-9][a-z0-9-]{0,31}'
RUN_PATTERN = r'[0-9]{1,20}-[0-9]{1,6}'
KEY_PATTERN = rf'db-backups/campus-snapshot-{LABEL_PATTERN}-{RUN_PATTERN}\.dump'
POD_WAIT_ROUNDS = 6
JOB_ROUNDS = 9  # 9 x 100 s fits inside the Job's 900 s deadline.

PACK = r"""
case "$RDS_JDBC_URL" in
  jdbc:postgresql://*) uri=${RDS_JDBC_URL#jdbc:} ;;
  *) echo 'invalid_connection_format'; exit 1 ;;
esac
case "$uri" in
  *@*|*\#*|*[[:space:]]*) echo 'invalid_connection_format'; exit 1 ;;
esac
PGOPTIONS="-c default_transaction_read_only=on" pg_dump -Fc --no-owner --no-acl --lock-wait-timeout=5s \
  --file=/work/campus.dump "$uri" 2>/dev/null || { echo 'dump_failed'; exit 1; }
pg_restore --list /work/campus.dump >/dev/null 2>&1 || { echo 'dump_unreadable'; exit 1; }
echo "dump|$(wc -c < /work/campus.dump | tr -d ' ')|$(sha256sum /work/campus.dump | cut -d' ' -f1)"
[ -f /axvar/ax.db ] || { echo 'ax_store_missing'; exit 1; }
cd /axvar
set -- ax.db
for extra in ax.db-wal ax.db-shm; do [ -f "$extra" ] && set -- "$@" "$extra"; done
tar -cf /work/ax.tar "$@" 2>/dev/null || { echo 'ax_pack_failed'; exit 1; }
echo "ax|$(wc -c < /work/ax.tar | tr -d ' ')|$(sha256sum /work/ax.tar | cut -d' ' -f1)"
"""
UPLOAD = r"""
key="db-backups/campus-snapshot-$SNAPSHOT_LABEL-$RUN_ID.dump"
ax_key="${key%.dump}.ax.tar"
for pair in "/work/campus.dump $key backup" "/work/ax.tar $ax_key ax-backup"; do
  set -- $pair
  aws s3 cp "$1" "s3://$S3_BUCKET/$2" --sse AES256 --only-show-errors >/dev/null 2>&1 || { echo 'upload_failed'; exit 1; }
  size=$(aws s3api head-object --bucket "$S3_BUCKET" --key "$2" --query ContentLength --output text 2>/dev/null) \
    || { echo 'upload_unverified'; exit 1; }
  [ "$size" = "$(wc -c < "$1" | tr -d ' ')" ] || { echo 'upload_size_mismatch'; exit 1; }
  echo "$3|$2|$size"
done
"""
DOWNLOAD = r"""
ax_key="${SOURCE_KEY%.dump}.ax.tar"
aws s3 cp "s3://$S3_BUCKET/$SOURCE_KEY" /work/target.dump --only-show-errors >/dev/null 2>&1 || { echo 'source_missing'; exit 1; }
aws s3 cp "s3://$S3_BUCKET/$ax_key" /work/target-ax.tar --only-show-errors >/dev/null 2>&1 || { echo 'source_missing'; exit 1; }
echo "source|$(wc -c < /work/target.dump | tr -d ' ')|$(wc -c < /work/target-ax.tar | tr -d ' ')"
"""
# From `pg_restore --data-only --table=flyway_schema_history` output, print the version of the latest successful
# migration (highest installed_rank with success = t, baseline rows without a version skipped). Column positions are
# read from the COPY header so a different column order still works.
FLYWAY_AWK = r"""
/^COPY .*flyway_schema_history \(/ {
  header = $0; sub(/^[^(]*\(/, "", header); sub(/\).*$/, "", header)
  n = split(header, names, /, */)
  for (i = 1; i <= n; i++) column[names[i]] = i
  inside = 1; next
}
inside && $0 == "\\." { inside = 0; next }
inside && $column["success"] == "t" && $column["version"] != "\\N" && $column["installed_rank"] + 0 > rank {
  rank = $column["installed_rank"] + 0; version = $column["version"]
}
END { print version }
"""
RESTORE_DB = r"""
case "$RDS_JDBC_URL" in
  jdbc:postgresql://*) uri=${RDS_JDBC_URL#jdbc:} ;;
  *) echo 'invalid_connection_format'; exit 1 ;;
esac
pg_restore --list /work/target.dump >/dev/null 2>&1 || { echo 'source_unreadable'; exit 1; }
tar -tf /work/target-ax.tar > /work/ax-members 2>/dev/null || { echo 'source_unreadable'; exit 1; }
grep -qx 'ax.db' /work/ax-members && ! grep -vxE 'ax\.db(-wal|-shm)?' /work/ax-members >/dev/null \
  || { echo 'source_unreadable'; exit 1; }
current=$(PGOPTIONS="-c default_transaction_read_only=on" psql -X -qAt --dbname="$uri" -c \
  "SELECT version FROM flyway_schema_history WHERE success AND version IS NOT NULL ORDER BY installed_rank DESC LIMIT 1" \
  2>/dev/null) || { echo 'schema_check_failed'; exit 1; }
pg_restore --data-only --table=flyway_schema_history --file=/work/flyway.sql /work/target.dump 2>/dev/null \
  || { echo 'schema_check_failed'; exit 1; }
saved=$(awk -F '\t' "$FLYWAY_AWK" /work/flyway.sql) || { echo 'schema_check_failed'; exit 1; }
echo "schema|$current|$saved"
[ -n "$current" ] && [ "$current" = "$saved" ] || { echo 'schema_changed'; exit 1; }
pg_restore --list /work/target.dump > /work/full.list 2>/dev/null || { echo 'source_unreadable'; exit 1; }
grep -vE "$RESTORE_SKIP" /work/full.list > /work/restore.list || { echo 'source_unreadable'; exit 1; }
echo "skipped|$(grep -cE "$RESTORE_SKIP" /work/full.list || true)"
PGOPTIONS="-c lock_timeout=30s" pg_restore --clean --if-exists --single-transaction --exit-on-error \
  --no-owner --no-acl --use-list=/work/restore.list --dbname="$uri" /work/target.dump >/dev/null 2>&1 \
  || { echo 'restore_failed'; exit 1; }
echo 'restored-db'
"""
# pg_restore --list entries left out of a restore: extensions (and their comments) belong to the RDS admin role, so
# the app role cannot drop or comment them and the single-transaction restore would roll back (run 47180851487).
RESTORE_SKIP = r'^[0-9]+; [0-9]+ [0-9]+ (EXTENSION -|COMMENT - EXTENSION) '
RESTORE_AX = r"""
rm -f /axvar/ax.db /axvar/ax.db-wal /axvar/ax.db-shm || { echo 'ax_restore_failed'; exit 1; }
tar -xf /work/target-ax.tar -C /axvar 2>/dev/null || { echo 'ax_restore_failed'; exit 1; }
[ -f /axvar/ax.db ] || { echo 'ax_restore_failed'; exit 1; }
echo 'restored-ax'
"""
FAILURES = {
    'invalid_connection_format': 'Unsupported JDBC connection format.',
    'dump_failed': 'pg_dump failed; nothing was changed.',
    'dump_unreadable': 'The dump could not be listed by pg_restore; nothing was changed.',
    'ax_store_missing': 'AX store /app/var/ax.db was not found; nothing was changed.',
    'ax_pack_failed': 'AX store could not be packed; nothing was changed.',
    'upload_failed': 'S3 backup upload failed; nothing was changed.',
    'upload_unverified': 'S3 backup could not be verified; nothing was changed.',
    'upload_size_mismatch': 'S3 backup size differs from the local file; nothing was changed.',
    'source_missing': 'The snapshot or its AX archive is not in S3; nothing was changed.',
    'source_unreadable': 'The snapshot or its AX archive is unreadable; nothing was changed.',
    'schema_check_failed': 'Could not compare the Flyway versions of the database and the snapshot; nothing was restored.',
    'schema_changed': 'The schema changed after this snapshot (Flyway versions differ); nothing was restored. '
                      'Use reset and reload the demo data instead.',
    'restore_failed': 'pg_restore failed and was rolled back (single transaction); AX was not touched.',
    'ax_restore_failed': 'Database was restored but the AX store was not; restore the AX archive before using AX.',
}


def snapshot_key(label, run_id):
    if not re.fullmatch(LABEL_PATTERN, label or ''):
        raise ValueError('Snapshot label must be 1-32 lowercase letters, digits or hyphens.')
    return f'db-backups/campus-snapshot-{label}-{run_id}.dump'


def ax_key(key):
    return key[:-len('.dump')] + '.ax.tar'


def require_restore_key(key):
    if not re.fullmatch(KEY_PATTERN, key or ''):
        raise ValueError('Restore needs an S3 key like db-backups/campus-snapshot-<label>-<run>.dump.')


def _container(name, image, script, env, mounts=()):
    return {
        'name': name, 'image': image, 'command': ['/bin/sh', '-ec', script], 'env': env,
        'volumeMounts': [{'name': 'work', 'mountPath': '/work'}, *mounts],
        'resources': {'requests': {'cpu': '50m', 'memory': '64Mi'}, 'limits': {'cpu': '500m', 'memory': '256Mi'}},
        'securityContext': {'allowPrivilegeEscalation': False, 'readOnlyRootFilesystem': True,
                            'capabilities': {'drop': ['ALL']}},
    }


def _database_env():
    return [
        {'name': variable, 'valueFrom': {'secretKeyRef': {'name': 'rds-credentials', 'key': key}}}
        for variable, key in (('RDS_JDBC_URL', 'SPRING_DATASOURCE_URL'), ('PGUSER', 'SPRING_DATASOURCE_USERNAME'),
                              ('PGPASSWORD', 'SPRING_DATASOURCE_PASSWORD'))
    ] + [{'name': 'PGSSLMODE', 'value': 'require'}, {'name': 'PGCONNECT_TIMEOUT', 'value': '5'},
         {'name': 'HOME', 'value': '/work'}]


def _s3_env(extra):
    return [{'name': variable, 'valueFrom': {'configMapKeyRef': {'name': 's3-config', 'key': variable}}}
            for variable in ('S3_BUCKET', 'AWS_REGION')] + [{'name': 'HOME', 'value': '/work'}] + \
        [{'name': name, 'value': value} for name, value in extra]


def _ax_mount(read_only):
    return [{'name': 'axvar', 'mountPath': '/axvar', 'readOnly': read_only}]


def _pack_and_upload(run_id, label):
    return [
        _container('pack', POSTGRES_IMAGE, PACK, _database_env(), _ax_mount(True)),
        _container('upload', AWS_CLI_IMAGE, UPLOAD, _s3_env((('SNAPSHOT_LABEL', label), ('RUN_ID', run_id)))),
    ]


def _job(namespace, name, init, main):
    pod = {
        'restartPolicy': 'Never', 'serviceAccountName': 's3-access', 'automountServiceAccountToken': False,
        'securityContext': {'runAsNonRoot': True, 'runAsUser': AX_USER, 'runAsGroup': AX_USER, 'fsGroup': AX_USER,
                            'seccompProfile': {'type': 'RuntimeDefault'}},
        'volumes': [{'name': 'work', 'emptyDir': {'sizeLimit': '1Gi'}},
                    {'name': 'axvar', 'persistentVolumeClaim': {'claimName': AX_VOLUME}}],
        'initContainers': init, 'containers': main,
    }
    return {'apiVersion': 'batch/v1', 'kind': 'Job', 'metadata': {'namespace': namespace, 'name': name},
            'spec': {'backoffLimit': 0, 'activeDeadlineSeconds': 900, 'ttlSecondsAfterFinished': 600,
                     'template': {'spec': pod}}}


def backup_manifest(namespace, name, run_id, label):
    snapshot_key(label, run_id)
    pack, upload = _pack_and_upload(run_id, label)
    return _job(namespace, name, [pack], [upload])


def restore_manifest(namespace, name, run_id, source_key):
    require_restore_key(source_key)
    return _job(namespace, name, [
        *_pack_and_upload(run_id, PRE_RESTORE_LABEL),
        _container('download', AWS_CLI_IMAGE, DOWNLOAD, _s3_env((('SOURCE_KEY', source_key),))),
        _container('restore-db', POSTGRES_IMAGE, RESTORE_DB, _database_env() + [{'name': 'FLYWAY_AWK', 'value': FLYWAY_AWK.replace('$', '$$')},
         {'name': 'RESTORE_SKIP', 'value': RESTORE_SKIP.replace('$', '$$')}]),
    ], [_container('restore-ax', POSTGRES_IMAGE, RESTORE_AX, [{'name': 'HOME', 'value': '/work'}], _ax_mount(False))])


def _kubectl(namespace, *args, stage):
    return checked('kubectl', '-n', namespace, *args, stage=stage)


def _wait_pods_gone(namespace, deployment):
    labels = json.loads(_kubectl(namespace, 'get', f'deploy/{deployment}', '-o',
                                 'jsonpath={.spec.selector.matchLabels}', stage='Read selector') or '{}')
    selector = ','.join(f'{key}={value}' for key, value in sorted(labels.items()))
    for _ in range(POD_WAIT_ROUNDS):
        if not _kubectl(namespace, 'get', 'pods', '-l', selector, '-o', 'name', stage='List pods'):
            return
        try:
            _kubectl(namespace, 'wait', '--for=delete', 'pod', '-l', selector, '--timeout=60s', stage='Wait pods')
        except RuntimeError:
            pass  # Checked again on the next round.
    raise RuntimeError(f'{deployment} pods are still running; nothing was changed.')


def _set_replicas(namespace, deployment, replicas, stage):
    # A Deployment patch, not `kubectl scale`: the campus runner role may patch deployments (deploy_campus.py
    # does), but the scale subresource was refused on 12/4. Both only change spec.replicas.
    _kubectl(namespace, 'patch', f'deploy/{deployment}', '--type=merge', '-p',
             json.dumps({'spec': {'replicas': replicas}}), stage=stage)


@contextmanager
def paused(namespace, deployments):
    """Scale the deployments to zero in order, run the body, then always scale them back in the same order."""
    recorded, failure = [], None
    try:
        for deployment in deployments:
            replicas = _kubectl(namespace, 'get', f'deploy/{deployment}', '-o', 'jsonpath={.spec.replicas}',
                                stage='Read replicas')
            recorded.append((deployment, int(replicas or 0)))
            _set_replicas(namespace, deployment, 0, 'Scale down')
        for deployment in deployments:
            _wait_pods_gone(namespace, deployment)
        yield
    except Exception as error:
        failure = error
        raise
    finally:
        problems = []
        for deployment, replicas in recorded:
            try:
                _set_replicas(namespace, deployment, replicas, 'Scale up')
                if replicas:
                    _kubectl(namespace, 'rollout', 'status', f'deploy/{deployment}', '--timeout=110s',
                             stage='Rollout status')
            except RuntimeError:
                problems.append(deployment)
        if problems:
            cause = f' First failure: {failure}' if failure else ''
            raise RuntimeError(f'Could not bring back {", ".join(problems)}; scale it up by hand.{cause}') from failure


def evidence(pack, upload):
    rows = {}
    for line in (pack + '\n' + upload).splitlines():
        parts = line.strip().split('|')
        if len(parts) == 3:
            rows[parts[0]] = parts[1:]
    try:
        (dump_size, dump_sha), (ax_size, ax_sha) = rows['dump'], rows['ax']
        (dump_key, dump_uploaded), (axk, ax_uploaded) = rows['backup'], rows['ax-backup']
    except (KeyError, ValueError):
        raise RuntimeError('Unexpected backup result format. Raw Job logs omitted.') from None
    if not (re.fullmatch(KEY_PATTERN, dump_key) and axk == ax_key(dump_key) and dump_size == dump_uploaded
            and ax_size == ax_uploaded and re.fullmatch('[0-9a-f]{64}', dump_sha) and re.fullmatch('[0-9a-f]{64}', ax_sha)):
        raise RuntimeError('Backup evidence does not match the uploaded objects. Raw Job logs omitted.')
    return [f'- Database: S3 `{dump_key}` ({dump_size} bytes, SHA-256 `{dump_sha}`), pg_restore --list OK',
            f'- AX store: S3 `{axk}` ({ax_size} bytes, SHA-256 `{ax_sha}`)']


def run(mode, namespace, run_id, label, source_key, run_job):
    """run_job(namespace, manifest, containers, rounds) -> {container: log}. Returns the Markdown summary."""
    if mode == 'backup':
        manifest = backup_manifest(namespace, f'cellsure-db-snap-backup-{run_id}', run_id, label)
        with paused(namespace, [AX]):
            logs = run_job(namespace, manifest, ['pack', 'upload'], JOB_ROUNDS)
        return '\n'.join(['### Campus snapshot backup', '', *evidence(logs['pack'], logs['upload']),
                          '- AX was stopped during the copy and started again.']) + '\n'
    manifest = restore_manifest(namespace, f'cellsure-db-snap-restore-{run_id}', run_id, source_key)
    with paused(namespace, [BACKEND, AX]):
        logs = run_job(namespace, manifest, ['pack', 'upload', 'download', 'restore-db', 'restore-ax'], JOB_ROUNDS)
    return '\n'.join(['### Campus snapshot restore', '', f'- Restored from `{source_key}` and `{ax_key(source_key)}`',
                      '- Backed up first (pre-restore):', *evidence(logs['pack'], logs['upload']),
                      '- Kept: audit.db, gateway.jsonl, departments.json, pseudonym list.',
                      '- Backend and AX were started again with their previous replica counts.']) + '\n'
