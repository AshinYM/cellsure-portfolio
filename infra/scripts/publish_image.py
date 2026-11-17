#!/usr/bin/env python3
"""Publish a tested main image to team Harbor; never deploy or change Git refs."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


REGISTRY = 'harbor.skala-gj.com'
PROJECT = 'g1-3'
REPOSITORY = 'SKALA4-YS/CELLSURE'
ROBOT_USERNAME = 'robot$g1-3+ci'
USERS = {'frontend': {'101', '101:101'}, 'backend': {'10001', '10001:10001'}}


def target(service, env):
    if service not in USERS:
        raise ValueError('Only frontend and backend images may be published.')
    if (env.get('GITHUB_ACTIONS') != 'true' or env.get('GITHUB_REPOSITORY') != REPOSITORY
            or env.get('GITHUB_REF') != 'refs/heads/main'
            or env.get('GITHUB_EVENT_NAME') not in {'push', 'workflow_dispatch'}):
        raise ValueError('Harbor publishing requires a main push/manual run in the team repository.')
    if not re.fullmatch(r'[0-9a-f]{40}', env.get('GITHUB_SHA', '')):
        raise ValueError('Expected a full source commit SHA.')
    for key in ['GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT']:
        if not re.fullmatch(r'[1-9][0-9]{0,19}', env.get(key, '')):
            raise ValueError('Expected a positive numeric ' + key + '.')
    tag = '-'.join(env[key] for key in ['GITHUB_SHA', 'GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT'])
    return f'{REGISTRY}/{PROJECT}/{service}:{tag}'


def tool(command, env=None, input=None):
    result = subprocess.run(command, env=env, input=input, text=True, capture_output=True,
                            timeout=300)
    if result.returncode:
        # CLI errors may echo credentials. Keep both stdout and stderr out of logs.
        raise RuntimeError(f'{command[0]} {command[1]} failed (exit {result.returncode}).')
    return result.stdout + result.stderr


def record(result, env):
    if env.get('GITHUB_OUTPUT'):
        with Path(env['GITHUB_OUTPUT']).open('a') as output:
            output.write(''.join(f'{key}={value}\n' for key, value in result.items()))
    if env.get('GITHUB_STEP_SUMMARY'):
        with Path(env['GITHUB_STEP_SUMMARY']).open('a') as summary:
            summary.write('\n## Harbor image published\n\n' +
                          '\n'.join(f'- {key}: `{value}`' for key, value in result.items()) +
                          '\n\nDeployment remains manual; no GitOps or cluster changes were made.\n')


def publish(service, env):
    image = target(service, env)
    username, password = env.get('HARBOR_USERNAME', ''), env.get('HARBOR_PASSWORD', '')
    if username != ROBOT_USERNAME or not password or any(c in password for c in '\r\n'):
        raise ValueError('Configure the team robot HARBOR_USERNAME and HARBOR_PASSWORD Secrets.')
    if tool(['git', 'rev-parse', 'HEAD']).strip() != env['GITHUB_SHA']:
        raise ValueError('Checked-out source does not match GITHUB_SHA.')
    local = 'cellsure-' + service + ':ci'
    info = json.loads(tool(['docker', 'image', 'inspect', local]))[0]
    if info.get('Os') != 'linux' or info.get('Architecture') != 'amd64':
        raise ValueError('Only linux/amd64 runtime images may be published to EKS.')
    if info.get('Config', {}).get('User') not in USERS[service]:
        raise ValueError('The runtime image must use the service non-root UID.')
    with tempfile.TemporaryDirectory(prefix='cellsure-harbor-auth-') as directory:
        docker_env = {**os.environ, **env, 'DOCKER_CONFIG': directory}
        docker_env.pop('HARBOR_USERNAME', None)
        docker_env.pop('HARBOR_PASSWORD', None)
        tool(['docker', 'login', REGISTRY, '--username', username, '--password-stdin'],
             env=docker_env, input=password)
        tool(['docker', 'tag', local, image], env=docker_env)
        pushed = tool(['docker', 'push', image], env=docker_env)
        match = re.search(r'\bdigest:\s+(sha256:[0-9a-f]{64})\b', pushed)
        if not match:
            raise RuntimeError('Registry push did not return an image digest; success not recorded.')
        reference = image.rsplit(':', 1)[0] + '@' + match.group(1)
        tool(['docker', 'manifest', 'inspect', reference], env=docker_env)
    result = {'image': image, 'digest': match.group(1), 'reference': reference,
              'source_sha': env['GITHUB_SHA']}
    record(result, env)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--service', choices=sorted(USERS), required=True)
    args = parser.parse_args()
    try:
        result = publish(args.service, os.environ)
    except (ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        parser.exit(1, str(error) + '\n')
    print('Published: ' + result['reference'])


if __name__ == '__main__':
    main()
