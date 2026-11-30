#!/usr/bin/env python3
"""Probe helper for AX containers (kubelet exec probe and Docker HEALTHCHECK). Exit 0 = healthy.

Agent-facing servers bind to loopback, which kubelet httpGet probes cannot reach, so probes run
this inside the container. `AX_HEALTH_MODE=tcp` only checks that the port accepts connections
(switch to it if a service does not serve /healthz and /readyz yet).
"""
import os
import socket
import sys
import urllib.error
import urllib.request
from urllib.parse import urlparse

TIMEOUT_SECONDS = 2


def check(url, mode):
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        print(f'unsupported probe URL {url!r}', file=sys.stderr)
        return 1
    try:
        if mode == 'tcp':
            port = parsed.port or (443 if parsed.scheme == 'https' else 80)
            socket.create_connection((parsed.hostname, port), timeout=TIMEOUT_SECONDS).close()
            return 0
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # probes never use the proxy
        with opener.open(url, timeout=TIMEOUT_SECONDS) as response:
            return 0 if 200 <= response.status < 300 else 1
    except (OSError, urllib.error.URLError) as error:
        print(f'probe failed: {error}', file=sys.stderr)
        return 1


def main(argv, env):
    switch = env.get('AX_HEALTH_REQUIRES')  # optional service: healthy while it is switched off
    if switch and env.get(switch) != 'true':
        return 0
    url = argv[0] if argv else env.get('AX_HEALTH_URL')
    if not url:
        return 0  # worker without a port: container liveness is the process itself
    return check(url, env.get('AX_HEALTH_MODE', 'http'))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:], dict(os.environ)))
