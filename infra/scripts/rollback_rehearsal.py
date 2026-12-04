#!/usr/bin/env python3
"""Local frontend rollback drill only: private temporary network, no DB/Secrets/cluster access."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time
import uuid


def validate_image(image):
    if not re.fullmatch(r'harbor\.skala-gj\.com/g1-3/frontend@sha256:[0-9a-f]{64}', image):
        raise ValueError('Only an immutable CellSure frontend image is allowed.')
    return image


def tool(command):
    result = subprocess.run(command, capture_output=True, text=True, timeout=180)
    if result.returncode:
        raise RuntimeError('Isolated Docker operation failed; raw diagnostics suppressed.')
    return result.stdout


def inspect_container(name):
    return json.loads(tool(['docker', 'container', 'inspect', name]))[0]


def remove_owned(name, run_id, image):
    info = inspect_container(name)
    if (info.get('Config', {}).get('Labels', {}).get('cellsure.rehearsal') != run_id
            or info.get('Config', {}).get('Image') != image):
        raise ValueError('Refusing to remove a container not owned by this rehearsal.')
    tool(['docker', 'rm', '--force', name])


def stage_name(run_id, stage):
    return f'cellsure-rehearsal-{run_id}-{stage}'


def run_arguments(run_id, image, broken, network='cellsure-rollback-isolated', stage='baseline'):
    validate_image(image)
    command = ['docker', 'run', '--detach', '--platform', 'linux/amd64',
               '--name', stage_name(run_id, stage),
               '--label', 'cellsure.rehearsal=' + run_id, '--network', network,
               '--read-only', '--user', '101:101',
               '--tmpfs', '/tmp:rw,nosuid,noexec,size=64m', '--cap-drop', 'ALL',
               '--security-opt', 'no-new-privileges', '--memory', '128m',
               '--cpus', '0.2', '--pids-limit', '64']
    if broken:
        command += ['--entrypoint', '/bin/false']
    return command + [image]


def frontend_fingerprint(name, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        info = inspect_container(name)
        if not info.get('State', {}).get('Running'):
            return None
        wget = ['docker', 'exec', name, 'wget', '-q', '-T', '2', '-O', '-']
        try:
            if tool([*wget, 'http://127.0.0.1:8080/healthz']).strip() == 'ok':
                body = tool([*wget, 'http://127.0.0.1:8080/index.html']).encode()
                if body and len(body) <= 2 * 1024 * 1024:
                    return hashlib.sha256(body).hexdigest()
        except RuntimeError:
            pass
        time.sleep(0.25)
    return None


def remove_network(name, run_id):
    info = json.loads(tool(['docker', 'network', 'inspect', name]))[0]
    if info.get('Labels', {}).get('cellsure.rehearsal') != run_id or info.get('Containers'):
        raise ValueError('Refusing to remove an unowned or occupied network.')
    tool(['docker', 'network', 'rm', name])


def run_stage(run_id, network, stage, image, broken):
    """Start one container and judge its health. Returns (index fingerprint, met the expected result)."""
    tool(run_arguments(run_id, image, broken, network, stage))
    name = stage_name(run_id, stage)
    fingerprint = frontend_fingerprint(name)
    status = inspect_container(name)['State']
    if not broken:
        return fingerprint, fingerprint is not None
    return fingerprint, fingerprint is None and status.get('Status') == 'exited' and status.get('ExitCode') == 1


def clean_up(containers, network, run_id):
    """Remove what this rehearsal left behind. Returns whether everything was removed."""
    complete = True
    for name, image in containers.items():
        try:
            remove_owned(name, run_id, image)
        except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired):
            complete = False
    try:
        remove_network(network, run_id)
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired):
        complete = False
    return complete


def rehearse(previous, candidate):
    previous, candidate = validate_image(previous), validate_image(candidate)
    for image in {previous, candidate}:
        tool(['docker', 'pull', '--platform', 'linux/amd64', image])
    run_id = uuid.uuid4().hex[:16]
    network = 'cellsure-rehearsal-' + run_id
    tool(['docker', 'network', 'create', '--internal', '--label',
          'cellsure.rehearsal=' + run_id, network])
    containers, stages = {}, []
    result = {'result': 'FAIL', 'at': datetime.now(timezone.utc).isoformat(),
              'scope': 'Local frontend runtime rollback; not a Kubernetes/GitOps/BE/DB drill.',
              'previous_image': previous, 'candidate_image': candidate}
    try:
        baseline = None
        for stage, image, broken in [('baseline', previous, False),
                                     ('candidate', candidate, False),
                                     ('fault', candidate, True), ('rollback', previous, False)]:
            name = stage_name(run_id, stage)
            containers[name] = image
            started = time.monotonic()
            fingerprint, good = run_stage(run_id, network, stage, image, broken)
            if stage == 'baseline':
                baseline = fingerprint
            if stage == 'rollback':
                good = good and fingerprint == baseline
                result['rollback_seconds'] = round(time.monotonic() - started, 3)
            stages.append({'stage': stage, 'expected_failure': broken, 'passed': good,
                           'index_sha256': fingerprint})
            if not good:
                raise RuntimeError('Rehearsal stage did not meet its expected health result.')
            remove_owned(name, run_id, image)
            del containers[name]
        result = {**result, 'result': 'PASS'}
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired):
        result = {**result, 'error': 'Rehearsal incomplete; inspect sanitized stage results.'}
    finally:
        result = {**result, 'stages': stages, 'cleanup_complete': clean_up(containers, network, run_id),
                  'temporary_resource_label': 'cellsure.rehearsal=' + run_id}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous-image', required=True)
    parser.add_argument('--candidate-image', required=True)
    parser.add_argument('--confirm-isolated', action='store_true', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        validate_image(args.previous_image)
        validate_image(args.candidate_image)
        with os.fdopen(os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as out:
            result = rehearse(args.previous_image, args.candidate_image)
            out.write(json.dumps(result, indent=2) + '\n')
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired):
        parser.exit(2, 'Rehearsal unavailable; check Docker, images and new report path.\n')
    print(json.dumps({'result': result['result'], 'cleanup_complete': result['cleanup_complete']}))
    return 0 if result['result'] == 'PASS' and result['cleanup_complete'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
