#!/usr/bin/env python3
"""Run the annual insights tests, then build the analysis service image from a minimal context (FR-E4-01).

The image runs only `annual_plan.insights_service`. It needs the analysis modules (ai-data/analysis) and the
CellSure API client from AX (ai-data/a2a/cellsure_ax). Dependencies come from two pinned files:
ai-data/analysis/annual_plan/requirements.txt (AI/Data, every package ==) and ai-data/a2a/requirements.txt.
"""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
ANALYSIS = ROOT / 'ai-data/analysis'
A2A = ROOT / 'ai-data/a2a'
CONTAINER = ROOT / 'infra/containers/analysis'
PINNED = re.compile(r'^[A-Za-z0-9_.\-\[\]]+==[A-Za-z0-9_.+\-]+$')
# Evaluation scripts, tests, sample data and docs never go into the image.
EXCLUDED_DIRS = {'tests', 'docs', 'mock_data', '__pycache__'}
EXCLUDED_FILES = re.compile(r'^eval_.*\.py$')
TESTS = 'tests/test_annual_insights.py'


def pinned_lines(path):
    lines = [l.strip() for l in path.read_text().splitlines() if l.strip() and not l.lstrip().startswith('#')]
    loose = [l for l in lines if not PINNED.match(l)]
    if not lines or loose:
        raise ValueError(f'{path.relative_to(ROOT)} must pin every package with ==: ' + ', '.join(loose or ['(empty)']))
    return lines


def copy_python(source_root, target_root, sources):
    for source in sources:
        target = target_root / source.relative_to(source_root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


def analysis_sources():
    def kept(path):
        relative = path.relative_to(ANALYSIS)
        return not EXCLUDED_DIRS.intersection(relative.parts[:-1]) and not EXCLUDED_FILES.match(relative.name)
    return [p for p in ANALYSIS.rglob('*.py') if kept(p)]


def stage_context(context, requirements):
    copy_python(ANALYSIS, context / 'analysis', analysis_sources())
    package = A2A / 'cellsure_ax'
    copy_python(A2A, context / 'a2a', [p for p in package.rglob('*.py') if '__pycache__' not in p.parts])
    (context / 'requirements.txt').write_text('\n'.join(requirements) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag', default='cellsure-analysis:local')
    parser.add_argument('--platform', default='linux/amd64')
    args = parser.parse_args()
    if not re.fullmatch(r'[a-z0-9][a-z0-9._/:-]*', args.tag):
        parser.error('Invalid local image tag')
    if not (ANALYSIS / 'annual_plan/insights_service.py').is_file():
        parser.error('Service not found: ai-data/analysis/annual_plan/insights_service.py')
    try:
        requirements = pinned_lines(ANALYSIS / 'annual_plan/requirements.txt') + pinned_lines(A2A / 'requirements.txt')
    except (OSError, ValueError) as error:
        parser.error(str(error))
    subprocess.run([sys.executable, '-m', 'pytest', '-q', TESTS], cwd=ANALYSIS, check=True)
    with tempfile.TemporaryDirectory(prefix='cellsure-analysis-image-') as temp:
        context = Path(temp)
        stage_context(context, requirements)
        subprocess.run(['docker', 'build', '--file', str(CONTAINER / 'Dockerfile'),
                        '--platform', args.platform, '--tag', args.tag, str(context)], check=True)
    print('Annual insights tests and local image build completed. No image pushed.')


if __name__ == '__main__':
    main()
