#!/usr/bin/env python3
"""Run the AX (ai-data/a2a) unit tests, then build its runtime image from a minimal context."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
A2A = ROOT / 'ai-data/a2a'
ANALYSIS = ROOT / 'ai-data/analysis'   # CELL-191: run-worker QnA bridge imports it (qna, contracts, llm_client)
ANALYSIS_SKIP = {'tests', 'mock_data', 'docs'}
CONTAINER = ROOT / 'infra/containers/a2a'
PINNED = re.compile(r'^[A-Za-z0-9_.\-\[\]]+==[A-Za-z0-9_.+\-]+$')


def check_requirements(path):
    lines = [l.strip() for l in path.read_text().splitlines() if l.strip() and not l.lstrip().startswith('#')]
    loose = [l for l in lines if not PINNED.match(l)]
    if not lines or loose:
        raise ValueError('requirements.txt must pin every package with ==: ' + ', '.join(loose or ['(empty)']))


def analysis_sources():
    """Runtime analysis modules only: no tests, mock data, docs, eval scripts, caches or dot folders (.env, .venv)."""
    for source in ANALYSIS.rglob('*.py'):
        parts = source.relative_to(ANALYSIS).parts
        if parts[0] in ANALYSIS_SKIP or parts[-1].startswith('eval_') or '__pycache__' in parts \
                or any(part.startswith('.') for part in parts):
            continue
        yield source


def stage_context(context):
    """Only the Python packages, pinned requirements and the two container scripts. No var/, tests, evals, .env."""
    package = A2A / 'cellsure_ax'
    sources = [p for p in package.rglob('*.py') if '__pycache__' not in p.parts]
    for source in sources:
        target = context / source.relative_to(A2A)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    for source in analysis_sources():
        target = context / 'analysis' / source.relative_to(ANALYSIS)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    shutil.copyfile(A2A / 'requirements.txt', context / 'requirements.txt')
    shutil.copyfile(CONTAINER / 'requirements-analysis.txt', context / 'requirements-analysis.txt')
    for name in ['entrypoint.py', 'healthcheck.py']:
        (context / 'container').mkdir(exist_ok=True)
        shutil.copyfile(CONTAINER / name, context / 'container' / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag', default='cellsure-ax:local')
    parser.add_argument('--platform', default='linux/amd64')
    args = parser.parse_args()
    if not re.fullmatch(r'[a-z0-9][a-z0-9._/:-]*', args.tag):
        parser.error('Invalid local image tag')
    if not (A2A / 'cellsure_ax/__init__.py').is_file():
        parser.error('AX package not found: ai-data/a2a/cellsure_ax/__init__.py')
    try:
        check_requirements(A2A / 'requirements.txt')
        check_requirements(CONTAINER / 'requirements-analysis.txt')
    except (OSError, ValueError) as error:
        parser.error(str(error))
    subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests'], cwd=A2A, check=True)
    with tempfile.TemporaryDirectory(prefix='cellsure-ax-image-') as temp:
        context = Path(temp)
        stage_context(context)
        subprocess.run(['docker', 'build', '--file', str(CONTAINER / 'Dockerfile'),
                        '--platform', args.platform, '--tag', args.tag, str(context)], check=True)
    print('AX unit tests and local image build completed. No image pushed.')


if __name__ == '__main__':
    main()
