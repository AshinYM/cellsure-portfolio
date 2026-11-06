#!/usr/bin/env python3
"""Validate the agreed frontend toolchain and build a lockfile-based Vite project."""
import argparse
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
NODE_VERSION = '24.22.2'
NPM_VERSION = '11.19.1'


def validate(project):
    required = ['package.json', 'package-lock.json', '.node-version']
    missing = [n for n in required if not (project / n).is_file()]
    if missing:
        raise ValueError('Frontend project not ready; required: ' + ', '.join(missing))
    data = json.loads((project / 'package.json').read_text())
    if (project / '.node-version').read_text().strip() != NODE_VERSION:
        raise ValueError('Expected .node-version ' + NODE_VERSION)
    if data.get('packageManager') != 'npm@' + NPM_VERSION:
        raise ValueError('Set packageManager to npm@' + NPM_VERSION)
    scripts = data.get('scripts', {})
    if not scripts.get('build'):
        raise ValueError('A real build script is required in package.json')
    if any((project / n).exists() for n in ['pnpm-lock.yaml', 'yarn.lock']):
        raise ValueError('Use package-lock.json consistently; resolve other lockfiles first.')
    return scripts


def build(project):
    scripts = validate(project)
    for cmd, expected in [('node', 'v' + NODE_VERSION), ('npm', NPM_VERSION)]:
        actual = subprocess.check_output([cmd, '--version'], text=True).strip()
        if actual != expected:
            raise ValueError(f'Expected {cmd} {expected}; found {actual}')
    subprocess.run(['npm', 'ci', '--no-audit', '--no-fund'], cwd=project, check=True)
    checks = ['npm ci']
    for name in ['lint', 'test:ci']:
        if scripts.get(name):
            subprocess.run(['npm', 'run', name], cwd=project, check=True)
            checks.append(name)
        else:
            print(name + ': SKIPPED (script not defined)')
    subprocess.run(['npm', 'run', 'build'], cwd=project, check=True)
    if not (project / 'dist/index.html').is_file():
        raise ValueError('Expected Vite output dist/index.html; review custom output settings.')
    checks.append('build')
    print('Frontend checks: ' + ', '.join(checks) + '. No deployment performed.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    try:
        if args.check_only:
            validate(ROOT / 'design-fe')
            print('Frontend contract valid; build not executed.')
        else:
            build(ROOT / 'design-fe')
    except (ValueError, json.JSONDecodeError) as e:
        parser.error(str(e))


if __name__ == '__main__':
    main()
