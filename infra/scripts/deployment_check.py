#!/usr/bin/env python3
"""Read-only CellSure deployment evidence. Never apply, sync, log in or read Secrets."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

RESOURCES = 'deployments,services,ingresses,pods'
IMAGE_ROOT = 'harbor.skala-gj.com/g1-3/'


def check(name, ok, detail):
    return {'name': name, 'state': 'PASS' if ok else 'FAIL', 'detail': detail}


def unknown(name, detail):
    return {'name': name, 'state': 'UNKNOWN', 'detail': detail}


def validate_image(service, value):
    if not re.fullmatch(re.escape(IMAGE_ROOT + service) + r'@sha256:[0-9a-f]{64}', value):
        raise ValueError('Expected the team service image pinned by sha256 digest.')
    return value


def validate_base_url(value):
    p = urlsplit(value)
    local = p.hostname in {'localhost', '127.0.0.1', '::1'}
    if (p.scheme != 'https' and not (p.scheme == 'http' and local)
            or not p.hostname or p.username or p.password or p.query or p.fragment
            or p.path not in {'', '/'}):
        raise ValueError('Use an HTTPS origin without credentials, query or path; HTTP is loopback-only.')
    return value.rstrip('/')


def validate_target(context, namespace):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,250}', context):
        raise ValueError('Invalid explicit Kubernetes context.')
    if not re.fullmatch(r'[a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?', namespace):
        raise ValueError('Invalid namespace.')


def read_json(command):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=25)
        if result.returncode:
            return None
        body = json.loads(result.stdout)
        return body if isinstance(body, dict) else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def complete_items(body):
    if not isinstance(body, dict):
        return None
    metadata = body.get('metadata', {})
    items = body.get('items')
    if not isinstance(metadata, dict) or metadata.get('continue') or not isinstance(items, list):
        return None
    if any(not isinstance(item, dict) or not isinstance(item.get('metadata'), dict) for item in items):
        return None
    return items


def in_cluster_resources(namespace):
    mount = Path('/var/run/secrets/kubernetes.io/serviceaccount')
    try:
        if mount.joinpath('namespace').read_text().strip() != namespace:
            return None
        token = mount.joinpath('token').read_text().strip()
        context = ssl.create_default_context(cafile=str(mount / 'ca.crt'))
        opener = build_opener(NoRedirect, HTTPSHandler(context=context))
        paths = [('Deployment', f'/apis/apps/v1/namespaces/{namespace}/deployments'),
                 ('Pod', f'/api/v1/namespaces/{namespace}/pods'),
                 ('Service', f'/api/v1/namespaces/{namespace}/services'),
                 ('Ingress', f'/apis/networking.k8s.io/v1/namespaces/{namespace}/ingresses')]
        items = []
        for kind, path in paths:
            request = Request('https://kubernetes.default.svc' + path,
                              headers={'Authorization': 'Bearer ' + token}, method='GET')
            with opener.open(request, timeout=10) as response:
                payload = response.read(16 * 1024 * 1024 + 1)
                if len(payload) > 16 * 1024 * 1024:
                    return None
                page = complete_items(json.loads(payload))
                if page is None:
                    return None
                items.extend({**item, 'kind': kind} for item in page)
        return {'items': items}
    except (OSError, URLError, ValueError, AttributeError):
        return None


def cluster_snapshot(context, namespace, in_cluster=False):
    validate_target(context, namespace)
    if in_cluster and context != 'in-cluster':
        raise ValueError('In-cluster mode requires context in-cluster and the mounted namespace.')
    body = (in_cluster_resources(namespace) if in_cluster else
            read_json(['kubectl', '--context', context, '--namespace', namespace,
                       '--request-timeout=15s', 'get', RESOURCES, '-o', 'json']))
    items = complete_items(body)
    if items is None:
        return {**unknown('cluster', 'Cluster unavailable; check network, authentication and RBAC.'),
                'items': None}
    return {'state': 'PASS', 'items': items}


def assess_workload(deployment, pods, service, image):
    name = 'cellsure-' + service
    if not deployment:
        return [check(name + '-rollout', False, 'Deployment missing.'),
                unknown(name + '-image', 'Deployment missing.'),
                unknown(name + '-runtime', 'Deployment missing.')]
    spec, status = deployment.get('spec', {}), deployment.get('status', {})
    desired = spec.get('replicas', 1)
    generation = deployment.get('metadata', {}).get('generation')
    ready = (isinstance(desired, int) and desired > 0 and generation is not None
             and status.get('observedGeneration', 0) >= generation
             and all(status.get(key, 0) == desired for key in
                     ['updatedReplicas', 'readyReplicas', 'availableReplicas']))
    containers = spec.get('template', {}).get('spec', {}).get('containers', [])
    declared = [c for c in containers if c.get('name') == service]
    pinned = len(declared) == 1 and declared[0].get('image') == image
    active = [p for p in pods if not p.get('metadata', {}).get('deletionTimestamp')
              and p.get('metadata', {}).get('labels', {}).get('app') == name]
    runtime = bool(active) and len(active) == desired and all(
        pod_matches(p, service, image) for p in active)
    return [check(name + '-rollout', ready, 'Positive replicas, observed generation and rollout counts.'),
            check(name + '-image', pinned, 'Deployment image equals the expected immutable reference.'),
            check(name + '-runtime', runtime, 'Active Pods ready with the expected runtime digest.')]


def pod_matches(pod, service, image):
    status = pod.get('status', {})
    containers = [c for c in status.get('containerStatuses', []) if c.get('name') == service]
    declared = [c for c in pod.get('spec', {}).get('containers', []) if c.get('name') == service]
    return (status.get('phase') == 'Running' and len(containers) == len(declared) == 1
            and containers[0].get('ready') is True and declared[0].get('image') == image
            and containers[0].get('imageID', '').split('@')[-1] == image.split('@')[-1])


def assess_service(resource, service):
    spec = resource.get('spec', {}) if resource else {}
    port = 80 if service == 'frontend' else 8080
    good = (spec.get('selector') == {'app': 'cellsure-' + service}
            and any(p.get('port') == port for p in spec.get('ports', [])))
    return check(service + '-service', good, 'Service selects the expected application and port.')


def assess_ingress(resource, hostname):
    spec = resource.get('spec', {}) if resource else {}
    annotations = resource.get('metadata', {}).get('annotations', {}) if resource else {}
    paths = [p for rule in spec.get('rules', []) if rule.get('host') == hostname
             for p in rule.get('http', {}).get('paths', [])]
    routes = {p.get('path'): p.get('backend', {}).get('service', {}) for p in paths}
    expected = {'/': {'name': 'cellsure-frontend', 'port': {'number': 80}},
                '/api': {'name': 'cellsure-backend', 'port': {'number': 8080}}}
    tls = any(hostname in entry.get('hosts', []) and entry.get('secretName')
              for entry in spec.get('tls', []))
    good = (routes == expected and len(paths) == 2 and tls
            and not annotations.get('nginx.ingress.kubernetes.io/rewrite-target'))
    return check('ingress', bool(good), 'HTTPS host and /api path preservation; frontend / routing.')


def assess_resources(items, images, namespace, hostname):
    scoped = [x for x in items if x.get('metadata', {}).get('namespace') == namespace]
    lookup = {(x.get('kind'), x.get('metadata', {}).get('name')): x for x in scoped}
    pods = [x for x in scoped if x.get('kind') == 'Pod']
    results = []
    for service, image in images.items():
        name = 'cellsure-' + service
        results += assess_workload(lookup.get(('Deployment', name)), pods, service, image)
        results.append(assess_service(lookup.get(('Service', name)), service))
    results.append(assess_ingress(lookup.get(('Ingress', 'cellsure-web')), hostname))
    return results


def assess_argo(app, revision):
    if app is None or revision is None:
        return unknown('argocd', 'Application name and exact GitOps revision must be verified.')
    status = app.get('status', {})
    sync, health = status.get('sync', {}), status.get('health', {})
    good = (sync.get('status') == 'Synced' and health.get('status') == 'Healthy'
            and sync.get('revision') == revision)
    return check('argocd', good, 'Synced, Healthy and exact expected GitOps revision.')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def http_snapshot(url):
    started = time.monotonic()
    try:
        request = Request(url, headers={'User-Agent': 'CellSure-read-only-check/1'}, method='GET')
        with build_opener(NoRedirect).open(request, timeout=10) as response:
            return {'status': response.status, 'body': response.read(65537),
                    'elapsed_ms': round((time.monotonic() - started) * 1000, 1)}
    except HTTPError as error:
        try:
            return {'status': error.code, 'body': error.read(65537),
                    'elapsed_ms': round((time.monotonic() - started) * 1000, 1)}
        except OSError:
            return None
        finally:
            error.close()
    except (OSError, URLError, ValueError):
        return None


def assess_http(name, response, contract):
    if response is None:
        return unknown(name, 'HTTP endpoint unavailable; no response body or headers recorded.')
    status, body = response['status'], response['body']
    good = False
    if contract == 'ok':
        good = status == 200 and body.strip() == b'ok'
    else:
        try:
            value = json.loads(body)
            if contract == 'unauthenticated':
                good = status == 401 and value.get('error', {}).get('code') == 'UNAUTHENTICATED'
            elif contract == 'status-up':
                good = status == 200 and value.get('status') == 'UP'
        except (ValueError, AttributeError, TypeError):
            pass
    return {**check(name, good, 'Expected HTTP status and agreed response contract; redirects not followed.'),
            'elapsed_ms': response.get('elapsed_ms')}


def pod_signals(items):
    if items is None:
        return None
    signals = []
    for item in items:
        meta = item.get('metadata', {})
        app = meta.get('labels', {}).get('app', '')
        if item.get('kind') != 'Pod' or app not in {'cellsure-frontend', 'cellsure-backend'}:
            continue
        if meta.get('deletionTimestamp'):
            continue
        states = item.get('status', {}).get('containerStatuses', [])
        signals.append({'service': app.removeprefix('cellsure-'),
                        'uid': meta.get('uid', meta.get('name')),
                        'restarts': sum(s.get('restartCount', 0) for s in states),
                        'oom_killed': any(s.get('lastState', {}).get('terminated', {}).get('reason')
                                          == 'OOMKilled' for s in states)})
    return signals


def verdict(results):
    return 'PASS' if results and all(c['state'] == 'PASS' for c in results) else 'NOT_READY'


def observe(args):
    images = {s: validate_image(s, getattr(args, s + '_image')) for s in ['frontend', 'backend']}
    origin = validate_base_url(args.base_url)
    snapshot = cluster_snapshot(args.context, args.namespace, args.in_cluster)
    items = snapshot['items']
    scoped = assess_resources(items or [], images, args.namespace, urlsplit(origin).hostname)
    if items is None:
        results = [unknown('cluster', snapshot['detail']),
                   *(unknown(item['name'], 'Cluster unavailable.') for item in scoped)]
    else:
        results = [check('cluster', True, 'Namespace resource list read.'), *scoped]
    app = read_json(['argocd', 'app', 'get', args.argo_app, '--output', 'json', '--grpc-web']) if args.argo_app else None
    results.append(assess_argo(app, args.gitops_revision))
    for name, path, contract in [('frontend-http', '/healthz', 'ok'),
                                 ('api-auth', '/api/v1/me', 'unauthenticated')]:
        results.append(assess_http(name, http_snapshot(origin + path), contract))
    results.append(assess_http('backend-readiness', http_snapshot(origin + args.readiness_path),
                              args.readiness_format) if args.readiness_path else
                   unknown('backend-readiness', 'BE readiness endpoint contract not provided.'))
    return {'at': datetime.now(timezone.utc).isoformat(), 'context': args.context,
            'namespace': args.namespace, 'result': verdict(results), 'checks': results,
            'pod_signals': pod_signals(snapshot['items']),
            'scope': 'Read-only infrastructure evidence; OAuth login and business flows are separate.'}


def write_report(path, report):
    payload = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    if path:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as stream:
            stream.write(payload)
    else:
        print(payload, end='')


def arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ['context', 'namespace', 'base-url', 'frontend-image', 'backend-image']:
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--argo-app')
    parser.add_argument('--in-cluster', action='store_true',
                        help='Use the mounted namespace-scoped service account; context must be in-cluster.')
    parser.add_argument('--gitops-revision', help='Full commit SHA of the deployment configuration.')
    parser.add_argument('--readiness-path', help='Agreed public read-only path; omit until BE provides it.')
    parser.add_argument('--readiness-format', choices=['ok', 'status-up'], default='status-up')
    parser.add_argument('--output', type=Path, help='Create a new owner-only JSON report; never overwrite.')
    args = parser.parse_args(argv)
    if args.gitops_revision and not re.fullmatch('[0-9a-f]{40}', args.gitops_revision):
        parser.error('GitOps revision must be a full commit SHA.')
    if args.argo_app and not re.fullmatch('[a-z0-9][-a-z0-9.]{0,252}', args.argo_app):
        parser.error('Invalid Argo application name.')
    path = args.readiness_path
    if path is not None and (not re.fullmatch(r'(/[A-Za-z0-9_.-]+)+', path)
                             or any(segment in {'.', '..'} for segment in path.split('/'))):
        parser.error('Readiness requires a single origin-relative path without traversal or query.')
    return parser, args


def main():
    parser, args = arguments()
    try:
        report = observe(args)
        write_report(args.output, report)
    except (ValueError, OSError):
        parser.exit(2, 'Check input contracts and choose a new output path; raw diagnostics suppressed.\n')
    return 0 if report['result'] == 'PASS' else 2


if __name__ == '__main__':
    raise SystemExit(main())
