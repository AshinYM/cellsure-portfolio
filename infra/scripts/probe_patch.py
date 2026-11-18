#!/usr/bin/env python3
"""Generate a review-only Kubernetes probe patch after BE supplies its health contract."""
import argparse
import json
import os
from pathlib import Path
import re


def health_path(path):
    if (not isinstance(path, str) or not re.fullmatch(r'/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*', path)):
        raise ValueError('Supply an agreed health path without credentials, query or traversal.')
    return path


def patch_for(readiness_path, liveness_path=None, port='http'):
    ready = health_path(readiness_path)
    if not (port == 'http' or isinstance(port, int) and 1 <= port <= 65535):
        raise ValueError('Health port must be http or an explicit numeric port.')
    container = {'name': 'backend', 'readinessProbe': {'$patch': 'replace',
        'httpGet': {'path': ready, 'port': port}, 'periodSeconds': 5,
        'timeoutSeconds': 2, 'failureThreshold': 3}}
    if liveness_path:
        live = health_path(liveness_path)
        if live == ready:
            raise ValueError('Use a separate dependency-independent liveness contract.')
        container = {**container, 'livenessProbe': {
            'httpGet': {'path': live, 'port': port}, 'periodSeconds': 10,
            'timeoutSeconds': 2, 'failureThreshold': 3}, 'startupProbe': {'$patch': 'replace',
            'httpGet': {'path': live, 'port': port}, 'periodSeconds': 5,
            'timeoutSeconds': 2, 'failureThreshold': 30}}
    return {'apiVersion': 'apps/v1', 'kind': 'Deployment',
            'metadata': {'name': 'cellsure-backend'},
            'spec': {'template': {'spec': {'containers': [container]}}}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--readiness-path', required=True)
    parser.add_argument('--liveness-path')
    parser.add_argument('--port', type=int, help='Omit to use the existing named port http.')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    try:
        patch = patch_for(args.readiness_path, args.liveness_path,
                          'http' if args.port is None else args.port)
        with os.fdopen(os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as out:
            out.write(json.dumps(patch, indent=2) + '\n')
    except (ValueError, OSError):
        parser.exit(2, 'Check the agreed health contract and choose a new output path.\n')
    print('Review-only patch created; no API implementation or cluster changes performed.')


if __name__ == '__main__':
    main()
