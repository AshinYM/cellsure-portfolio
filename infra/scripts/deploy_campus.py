#!/usr/bin/env python3
"""Publish immutable CellSure images and roll them out through the campus runner."""
import argparse
import base64
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from contextlib import contextmanager
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

REPOSITORY = 'SKALA4-YS/CELLSURE'
PRODUCTION = Path(__file__).resolve().parents[1] / 'k8s/product/production'
SERVICES = ('backend', 'frontend')
INGRESS = 'ingress/cellsure-web'
CONFIG_REVISION = 'cellsure.skala-gj.com/manifest-sha'
INGRESS_ALLOWLIST = 'nginx.ingress.kubernetes.io/whitelist-source-range'
DOMAIN = 'https://g1-3.skala-gj.com'
COMMIT_PATTERN = r'[0-9a-f]{40}'
DIGEST_PATTERN = r'sha256:[0-9a-f]{64}'


def load_config(raw):
    config = json.loads(raw)
    if not isinstance(config, dict):
        raise ValueError('Campus configuration must be a JSON object.')
    expected = {
        'githubRepo': [REPOSITORY],
        'branch': 'main',
        'region': 'ap-northeast-2',
        'eksCluster': 'skala-gj',
        'namespace': 'g1-3',
        'ecrRepository': 'teams/g1-3/app',
    }
    for key, value in expected.items():
        if config.get(key) != value:
            raise ValueError(f'Invalid campus deployment target field: {key}.')
    account = config.get('awsAccountId')
    if not isinstance(account, str) or not re.fullmatch(r'\d{12}', account):
        raise ValueError('Invalid AWS account ID.')
    if config.get('roleArn') != f'arn:aws:iam::{account}:role/gha-g1-3':
        raise ValueError('Invalid campus role ARN.')
    cidrs = config.get('classroomCidr')
    if not isinstance(cidrs, list) or not cidrs:
        raise ValueError('At least one campus CIDR is required.')
    try:
        networks = [ipaddress.IPv4Network(cidr) for cidr in cidrs]
        if any(not isinstance(cidr, str) or '/' not in cidr or network.prefixlen == 0
               for cidr, network in zip(cidrs, networks)):
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError('Campus CIDRs must be IPv4 ranges with an explicit non-zero prefix.') from None
    return config


def run(*args, input_text=None):
    result = subprocess.run(args, input=input_text, text=True, capture_output=True)
    if result.returncode:
        verb = args[3] if args[1] == '-n' else args[1]
        raise RuntimeError(f'{args[0]} {verb} failed: {result.stderr.strip()}')
    return result.stdout


def registry(config):
    return f'{config["awsAccountId"]}.dkr.ecr.{config["region"]}.amazonaws.com'


def active_docker_host():
    host = os.environ.get('DOCKER_HOST')
    if os.environ.get('DOCKER_CONTEXT') or not host:
        context = run('docker', 'context', 'show').strip()
        host = run('docker', 'context', 'inspect', context, '--format', '{{.Endpoints.docker.Host}}').strip()
    if not host.startswith('unix://'):
        raise RuntimeError('Campus deployment requires a local Docker socket.')
    return host


def image_digest(config, tag):
    response = json.loads(run(
        'aws', 'ecr', 'batch-get-image', '--registry-id', config['awsAccountId'],
        '--repository-name', config['ecrRepository'], '--image-ids', f'imageTag={tag}',
        '--output', 'json',
    ))
    images, failures = response.get('images', []), response.get('failures', [])
    if not images and len(failures) == 1 and failures[0]['failureCode'] == 'ImageNotFound':
        return None
    if len(images) == 1 and not failures:
        digest = images[0]['imageId']['imageDigest']
        if re.fullmatch(DIGEST_PATTERN, digest):
            return digest
    raise RuntimeError(f'ECR could not confirm the digest for {tag}.')


def publish_image(config, service, sha):
    tag = f'{service}-{sha}'
    image = f'{registry(config)}/{config["ecrRepository"]}:{tag}'
    digest = image_digest(config, tag)
    if not digest:
        run('docker', 'tag', f'cellsure-{service}:campus', image)
        run('docker', 'push', image)
        digest = image_digest(config, tag)
        if not digest:
            raise RuntimeError(f'ECR did not return the published digest for {tag}.')
    return f'{image}@{digest}'


def render_manifest(template, images, cidrs):
    values = {f'cellsure-{service}:release-required': images[service] for service in SERVICES}
    values['CAMPUS_CIDR_REQUIRED'] = json.dumps(','.join(cidrs))
    for marker, value in values.items():
        if template.count(marker) != 1:
            raise ValueError(f'Expected one production template marker: {marker}.')
        template = template.replace(marker, value)
    return template


def manifest_revision(template, cidrs):
    return hashlib.sha256((template + '\n' + ','.join(cidrs)).encode()).hexdigest()


def deployment_name(service):
    return f'deployment/cellsure-{service}'


def pod_spec(deployment):
    return deployment.get('spec', {}).get('template', {}).get('spec', {})


def container_image(deployment, service):
    return next(
        (container['image'] for container in pod_spec(deployment).get('containers', [])
         if container['name'] == service), '',
    )


def require_forward_release(workloads, images, sha):
    for service, deployment in workloads.items():
        old_image = container_image(deployment, service)
        prefix = images[service].split(':', 1)[0] + f':{service}-'
        match = re.fullmatch(re.escape(prefix) + f'({COMMIT_PATTERN})@{DIGEST_PATTERN}', old_image)
        if match and match[1] != sha:
            request = Request(
                f'https://api.github.com/repos/{REPOSITORY}/compare/{match[1]}...{sha}',
                headers={'Authorization': 'Bearer ' + os.environ['GH_TOKEN'],
                         'Accept': 'application/vnd.github+json'},
            )
            with urlopen(request, timeout=15) as response:
                if json.load(response)['status'] != 'ahead':
                    raise RuntimeError('A newer or diverging release is already recorded in EKS.')


def rollout(config, images, sha):
    def k(*args, **kwargs):
        return run('kubectl', '-n', config['namespace'], *args, **kwargs)

    def get(object_name):
        return json.loads(k('get', object_name, '--ignore-not-found', '-o', 'json') or '{}')

    template = run('kubectl', 'kustomize', str(PRODUCTION))
    manifest = render_manifest(template, images, config['classroomCidr'])
    revision = manifest_revision(template, config['classroomCidr'])
    workloads = {service: get(deployment_name(service)) for service in SERVICES}
    require_forward_release(workloads, images, sha)
    ingress = get(INGRESS)
    annotations = ingress.get('metadata', {}).get('annotations', {})
    apply_manifest = (
        annotations.get(CONFIG_REVISION) != revision
        or annotations.get(INGRESS_ALLOWLIST) != ','.join(config['classroomCidr'])
        or ingress.get('spec', {}).get('ingressClassName') != 'nginx'
        or any(not deployment or pod_spec(deployment).get('imagePullSecrets')
               for deployment in workloads.values())
    )
    if apply_manifest:
        k('apply', '--dry-run=server', '-f', '-', input_text=manifest)
        k('apply', '-f', '-', input_text=manifest)
    for service in SERVICES:
        name = deployment_name(service)
        if apply_manifest:
            # A pull secret left by a different field manager can survive client-side apply.
            if pod_spec(get(name)).get('imagePullSecrets'):
                k('patch', name, '--type=merge', '-p',
                  '{"spec":{"template":{"spec":{"imagePullSecrets":null}}}}')
        else:
            k('set', 'image', name, f'{service}={images[service]}')
        k('rollout', 'status', name, '--timeout=300s')
        active = get(name)
        if container_image(active, service) != images[service] or pod_spec(active).get('imagePullSecrets'):
            raise RuntimeError(f'{name} does not match the requested ECR configuration.')
    smoke_test()
    if apply_manifest:
        k('annotate', '--overwrite', INGRESS, f'{CONFIG_REVISION}={revision}')


def smoke_test():
    for attempt in range(6):
        try:
            with urlopen(DOMAIN + '/healthz', timeout=5) as response:
                if response.status != 200 or response.read(64).strip() != b'ok':
                    raise RuntimeError('Frontend health response differs from the contract.')
            try:
                with urlopen(DOMAIN + '/api/v1/me', timeout=5):
                    raise RuntimeError('Anonymous API request did not return HTTP 401.')
            except HTTPError as error:
                if error.code != 401:
                    raise
            return
        except (URLError, TimeoutError, RuntimeError):
            if attempt == 5:
                raise
            time.sleep(5)


def verify_checkout_and_account(config, sha):
    if run('git', 'rev-parse', 'HEAD').strip() != sha:
        raise ValueError('The checkout and workflow SHAs must match.')
    caller_account = run('aws', 'sts', 'get-caller-identity', '--query', 'Account', '--output', 'text',
                         '--region', config['region']).strip()
    if caller_account != config['awsAccountId']:
        raise RuntimeError('AWS caller account does not match the campus deployment configuration.')


@contextmanager
def ecr_session(config):
    """Give this job its own registry credentials and kubeconfig without invoking the native keychain."""
    docker_host = active_docker_host()
    with tempfile.TemporaryDirectory(prefix='cellsure-campus-') as temporary:
        os.environ.pop('DOCKER_CONTEXT', None)
        os.environ['DOCKER_HOST'] = docker_host
        os.environ['DOCKER_CONFIG'] = temporary
        os.environ['KUBECONFIG'] = str(Path(temporary) / 'kubeconfig')
        password = run('aws', 'ecr', 'get-login-password').strip()
        if not password:
            raise RuntimeError('ECR did not return a registry password.')
        auth = base64.b64encode(f'AWS:{password}'.encode()).decode('ascii')
        docker_config = Path(temporary) / 'config.json'
        with docker_config.open('w') as file:
            json.dump({'auths': {registry(config): {'auth': auth}}}, file)
        docker_config.chmod(0o600)
        yield


def require_event(event, description):
    if (os.environ.get('GITHUB_EVENT_NAME'), os.environ.get('GITHUB_REPOSITORY'),
            os.environ.get('GITHUB_REF')) != (event, REPOSITORY, 'refs/heads/main'):
        raise ValueError(f'{description} in the registered repository.')


def deploy(config, sha):
    if not re.fullmatch(COMMIT_PATTERN, sha):
        raise ValueError('A full Git commit SHA is required.')
    require_event('push', 'Deployment requires a main push')
    verify_checkout_and_account(config, sha)
    with ecr_session(config):
        images = {service: publish_image(config, service, sha) for service in SERVICES}
        run('aws', 'eks', 'update-kubeconfig', '--name', config['eksCluster'], '--region', config['region'])
        rollout(config, images, sha)
    summary = '\n'.join(f'- `{image.split("/", 1)[1]}`' for image in images.values())
    with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as output:
        output.write(f'### CellSure production · `{sha}`\n\n{summary}\n\nFE/BE rollout, /healthz and API 401 verified.\n')


# 쿠버네티스를 바꾸지 않고 이미지만 게시하는 서비스: 매니페스트(디렉터리)에 digest를 사람이 넣고 적용한다.
MANUAL_IMAGES = {
    'ax': ('AX', 'infra/k8s/product/ax'),
    'analysis': ('annual insights analysis', 'infra/k8s/product/annual-insights'),
}


def publish_manual(config, sha, service):
    """CELL-211 / FR-E4-01: publish an image built as cellsure-<service>:campus as <service>-<sha>. No Kubernetes change."""
    if not re.fullmatch(COMMIT_PATTERN, sha):
        raise ValueError('A full Git commit SHA is required.')
    title, manifests = MANUAL_IMAGES[service]
    require_event('workflow_dispatch', f'{title} publishing requires a manual run on main')
    verify_checkout_and_account(config, sha)
    with ecr_session(config):
        image = publish_image(config, service, sha)
    # 로그에도 digest를 남긴다(레지스트리 호스트=계정 ID는 제외). 실행 요약을 못 보는 곳에서 확인용.
    print(f'{title} image published: {image.split("/", 1)[1]}', flush=True)
    with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as output:
        output.write(f'### CellSure {title} image · `{sha}`\n\n- `{image.split("/", 1)[1]}`\n\n'
                     f'Published only. Set this digest in {manifests} before applying.\n')
    return image


def publish_ax(config, sha):
    return publish_manual(config, sha, 'ax')


def publish_analysis(config, sha):
    return publish_manual(config, sha, 'analysis')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('prepare', 'deploy', 'publish-ax', 'publish-analysis'))
    args = parser.parse_args()
    config = {}
    try:
        config = load_config(os.environ['CAMPUS_DEPLOY_CONFIG'])
        if args.mode == 'prepare':
            with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
                output.write(f'role_arn={config["roleArn"]}\n')
        elif args.mode == 'deploy':
            deploy(config, os.environ['GITHUB_SHA'])
        elif args.mode == 'publish-ax':
            publish_ax(config, os.environ['GITHUB_SHA'])
        else:
            publish_analysis(config, os.environ['GITHUB_SHA'])
    except (KeyError, ValueError, RuntimeError, OSError) as error:
        message = str(error)
        for value in (config.get('awsAccountId'), config.get('roleArn'), *config.get('classroomCidr', [])):
            if value:
                message = message.replace(value, '[redacted]')
        parser.exit(1, f'Campus deployment: {message}\n')


if __name__ == '__main__':
    main()
