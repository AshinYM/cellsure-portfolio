#!/usr/bin/env python3
"""Run the PR checks for the areas changed since a base ref, locally or on the campus runner.

Temporary while GitHub-hosted Actions minutes are exhausted (until 2027-01-01).
Usage: python3 infra/scripts/verify_local.py --base origin/<PR base branch> [--all]
Prints a Markdown summary to paste into the PR "검증 결과" and exits non-zero if any check fails.
"""
import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
AREA_ORDER = ['backend', 'frontend', 'mobile', 'infra', 'hooks']
AREA_NAMES = {'backend': 'BE', 'frontend': 'FE', 'mobile': '모바일', 'infra': '인프라', 'hooks': '훅',
              'secrets': '비밀값'}
AREA_PATHS = {
    'backend': ('be/', 'infra/containers/backend.Dockerfile', 'infra/scripts/build_backend.py',
                'infra/scripts/tests/test_build_backend.py', '.github/workflows/backend.yml'),
    'frontend': ('design-fe/', 'infra/containers/frontend/', 'infra/scripts/build_frontend.py',
                 'infra/scripts/verify_frontend_runtime.py', 'infra/scripts/tests/test_frontend_image.py',
                 '.github/workflows/frontend.yml'),
    'mobile': ('mobile/', '.github/workflows/mobile.yml'),
    'infra': ('infra/', '.github/workflows/', '.gitignore'),
    'hooks': ('.githooks/',),
}
GITLEAKS_IMAGE = ('ghcr.io/gitleaks/gitleaks:v8.30.1@sha256:'
                  'c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f')
GITLEAKS_FLAGS = ('--redact=100', '--max-archive-depth=2', '--max-decode-depth=2', '--exit-code=10')
NPM_CI = ('npm', 'ci', '--no-audit', '--no-fund')


@dataclass(frozen=True)
class Check:
    area: str
    command: tuple
    cwd: str = '.'
    needs_postgres: bool = False

    @property
    def label(self):
        return ' '.join(self.command)


@dataclass(frozen=True)
class Result:
    check: Check
    returncode: int
    seconds: float


def areas_for(paths):
    changed = {area for path in paths for area, prefixes in AREA_PATHS.items() if path.startswith(prefixes)}
    return [area for area in AREA_ORDER if area in changed]


def unittest_check(area, pattern):
    return Check(area, ('python3', '-m', 'unittest', 'discover', '-s', 'infra/scripts/tests', '-p', pattern))


def area_checks(area, base):
    if area == 'backend':
        return [unittest_check(area, 'test_build_backend.py'), unittest_check(area, 'test_publish_image.py'),
                Check(area, ('bash', './gradlew', '--no-daemon', 'clean', 'test'), 'be/cellsure', True)]
    if area == 'frontend':
        return [Check(area, ('python3', 'infra/scripts/build_frontend.py', '--check-only')),
                unittest_check(area, 'test_frontend_image.py'),
                Check(area, NPM_CI, 'design-fe'), Check(area, ('npm', 'run', 'test:ci'), 'design-fe'),
                Check(area, ('npm', 'run', 'build'), 'design-fe')]
    if area == 'mobile':
        return [Check(area, NPM_CI, 'mobile'), Check(area, ('npm', 'run', 'test:ci'), 'mobile'),
                Check(area, ('npm', 'run', 'build'), 'mobile')]
    if area == 'infra':
        return [Check(area, ('bash', '-n', 'infra/scripts/eks-preflight.sh')),
                Check(area, ('python3', '-m', 'compileall', '-q', 'infra/dev', 'infra/scripts')),
                Check(area, ('python3', '-m', 'unittest', 'discover', '-s', 'infra/scripts/tests')),
                Check(area, ('git', 'diff', '--check', f'{base}...HEAD'))]
    return [Check(area, ('python3', '-m', 'unittest', 'discover', '-s', '.githooks/tests'))]


def secrets_check(base):
    log_opts = f'--log-opts={base}..HEAD'
    if shutil.which('gitleaks'):
        return Check('secrets', ('gitleaks', 'git', '.', log_opts, *GITLEAKS_FLAGS))
    return Check('secrets', ('docker', 'run', '--rm', '--network', 'none', '-v', f'{ROOT}:/repo:ro', '-w', '/repo',
                             '-e', 'GIT_CONFIG_COUNT=1', '-e', 'GIT_CONFIG_KEY_0=safe.directory',
                             '-e', 'GIT_CONFIG_VALUE_0=/repo', GITLEAKS_IMAGE, 'git', '/repo', log_opts,
                             *GITLEAKS_FLAGS))


def plan(areas, base):
    checks = [check for area in areas for check in area_checks(area, base)]
    return [*checks, secrets_check(base)]


def run_check(check):
    print(f'\n[verify] {AREA_NAMES[check.area]} · {check.label}', flush=True)
    if not check.needs_postgres:
        return subprocess.run(check.command, cwd=ROOT / check.cwd).returncode
    import build_backend  # Reuse the disposable PostgreSQL used by CI and the campus deploy.
    with build_backend.test_postgres() as env:
        return subprocess.run(check.command, cwd=ROOT / check.cwd, env=env).returncode


def run_all(checks, runner=run_check):
    results = []
    for check in checks:
        started = time.monotonic()
        results.append(Result(check, runner(check), time.monotonic() - started))
    return results


def passed(results):
    return all(result.returncode == 0 for result in results)


def summary(results, sha, base, areas):
    lines = ['- 검증: `python3 infra/scripts/verify_local.py`',
             f'- 실행 커밋: {sha} (기준 {base})',
             f'- 바뀐 영역: {", ".join(areas) or "없음(비밀값 검사만)"}',
             '', '| 검사 | 결과 | 시간 |', '| --- | --- | --- |']
    for result in results:
        outcome = '통과' if result.returncode == 0 else f'실패({result.returncode})'
        lines.append(f'| {AREA_NAMES[result.check.area]} · `{result.check.label}` | {outcome} | '
                     f'{result.seconds:.0f}초 |')
    return '\n'.join(lines)


def git_lines(*args):
    output = subprocess.run(['git', *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout
    return [line for line in output.splitlines() if line]


def changed_paths(base):
    committed = git_lines('diff', '--name-only', f'{base}...HEAD')
    uncommitted = git_lines('diff', '--name-only', 'HEAD')
    return list(dict.fromkeys([*committed, *uncommitted]))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--base', default='origin/main', help='PR base ref, e.g. origin/frontend')
    parser.add_argument('--all', action='store_true', help='Run every area regardless of changes')
    args = parser.parse_args()
    try:
        git_lines('rev-parse', '--verify', f'{args.base}^{{commit}}')
    except subprocess.CalledProcessError:
        parser.error(f'Unknown base ref {args.base}; run git fetch origin first.')
    areas = AREA_ORDER if args.all else areas_for(changed_paths(args.base))
    results = run_all(plan(areas, args.base))
    text = summary(results, git_lines('rev-parse', '--short', 'HEAD')[0], args.base, areas)
    print('\n' + text)
    step_summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if step_summary:
        with open(step_summary, 'a', encoding='utf-8') as handle:
            handle.write(text + '\n')
    return 0 if passed(results) else 1


if __name__ == '__main__':
    sys.exit(main())
