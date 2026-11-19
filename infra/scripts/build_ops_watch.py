#!/usr/bin/env python3
"""Build the stdlib-only watcher locally from a bounded context; never publish or deploy."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def build(tag):
    if not re.fullmatch(r'cellsure-ops-watch:[a-z0-9][a-z0-9_.-]{0,100}', tag):
        raise ValueError('Use a local cellsure-ops-watch tag.')
    with tempfile.TemporaryDirectory(prefix='cellsure-ops-build-') as directory:
        context = Path(directory)
        shutil.copy2(ROOT / 'infra/containers/ops/Dockerfile', context / 'Dockerfile')
        for script in ['deployment_check.py', 'ops_watch.py']:
            shutil.copy2(ROOT / 'infra/scripts' / script, context / script)
        subprocess.run(['docker', 'build', '--platform', 'linux/amd64', '--tag', tag,
                        str(context)], check=True, timeout=300)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag', required=True)
    args = parser.parse_args()
    try:
        build(args.tag)
    except (ValueError, OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        parser.exit(2, 'Local watcher image build failed. No push or deployment performed.\n')


if __name__ == '__main__':
    main()
