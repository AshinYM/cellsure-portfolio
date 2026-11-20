#!/usr/bin/env python3
"""Verify the nginx runtime with disposable synthetic files and a local-only port."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('frontend', ROOT / 'infra/scripts/build_frontend.py')
frontend = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(frontend)


def docker(*args):
    return subprocess.check_output(['docker', *args], text=True).strip()


def request(base, path):
    try:
        with urllib.request.urlopen(base + path, timeout=3) as response:
            return response.status, dict(response.headers), response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read().decode()


def cleanup(*args):
    result = subprocess.run(['docker', *args], capture_output=True, text=True, check=False)
    if result.returncode and 'no such' not in result.stderr.lower():
        print('Test resource cleanup failed: docker ' + ' '.join(args))


def check_security_headers(headers, path):
    assert headers.get('X-Content-Type-Options') == 'nosniff', path
    assert headers.get('X-Frame-Options') == 'DENY', path
    policy = {rule.strip() for rule in headers.get('Content-Security-Policy', '').split(';')}
    assert {"script-src 'self'", "frame-ancestors 'none'", "object-src 'none'"} <= policy, path


def check_http(base):
    deadline = time.monotonic() + 30
    while True:
        try:
            if request(base, '/healthz')[0] == 200:
                break
        except (OSError, TimeoutError):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError('Frontend health endpoint did not become ready.')
        time.sleep(0.2)
    for path in ['/', '/versions/synthetic/gaps', '/index.html']:
        status, headers, body = request(base, path)
        assert status == 200 and 'CELLSURE_SYNTHETIC_RUNTIME' in body, path
        assert headers.get('Cache-Control') == 'no-cache', path
        check_security_headers(headers, path)
    status, headers, body = request(base, '/assets/app-a1b2c3d4.js')
    assert status == 200 and body == '/* synthetic asset */'
    assert 'immutable' in headers.get('Cache-Control', '')
    check_security_headers(headers, '/assets/app-a1b2c3d4.js')
    for path in ['/assets/missing.js', '/api', '/api/v1/me', '/.env']:
        status, headers, body = request(base, path)
        assert status == 404 and 'CELLSURE_SYNTHETIC_RUNTIME' not in body, path
        check_security_headers(headers, path)


def main():
    suffix = uuid.uuid4().hex[:12]
    name, image = 'cellsure-frontend-check-' + suffix, 'cellsure-frontend-check:' + suffix
    try:
        with tempfile.TemporaryDirectory(prefix='cellsure-frontend-check-') as directory:
            project = Path(directory)
            (project / 'dist/assets').mkdir(parents=True)
            (project / 'dist/index.html').write_text('<html>CELLSURE_SYNTHETIC_RUNTIME</html>')
            (project / 'dist/assets/app-a1b2c3d4.js').write_text('/* synthetic asset */')
            (project / 'dist/.env').write_text('SYNTHETIC_ONLY=not-a-credential')
            frontend.build_image(project, image, 'linux/amd64')
        docker('run', '--detach', '--platform', 'linux/amd64', '--name', name,
               '--read-only', '--cap-drop=ALL',
               '--security-opt=no-new-privileges', '--tmpfs', '/tmp:rw,nosuid,noexec,size=64m,mode=1777',
               '--publish', '127.0.0.1::8080', image)
        address = docker('port', name, '8080/tcp')
        assert address.startswith('127.0.0.1:')
        check_http('http://' + address)
        assert docker('exec', name, 'id', '-u') == '101'
        docker('exec', name, 'test', '!', '-e', '/usr/share/nginx/html/.env')
        print('PASS: amd64, uid101, read-only, health, SPA refresh, cache, security headers, API and env exclusion.')
    finally:
        cleanup('rm', '--force', name)
        cleanup('image', 'rm', image)


if __name__ == '__main__':
    main()
