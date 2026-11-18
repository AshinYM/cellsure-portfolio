#!/usr/bin/env python3
"""Create a local disabled GitOps review from verified main image publications; never push."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

REPOSITORY = 'SKALA4-YS/CELLSURE'
ROOT = Path(__file__).resolve().parents[2]
PRODUCT = ROOT / 'infra/k8s/product'
INPUTS = {
    'frontend': ['design-fe/', 'infra/containers/frontend/', 'infra/scripts/build_frontend.py',
                 'infra/scripts/verify_frontend_runtime.py', 'infra/scripts/publish_image.py',
                 '.github/workflows/frontend.yml'],
    'backend': ['be/', 'infra/containers/backend.Dockerfile', 'infra/scripts/build_backend.py',
                'infra/scripts/publish_image.py', '.github/workflows/backend.yml']}


def read_tool(command):
    result = subprocess.run(command, capture_output=True, text=True, timeout=90)
    if result.returncode:
        raise ValueError('Read-only tool failed; raw diagnostics suppressed.')
    return result.stdout


def publication(service, run, jobs, logs):
    if (service not in INPUTS or run.get('repository', {}).get('full_name') != REPOSITORY
            or run.get('head_branch') != 'main' or run.get('event') not in {'push', 'workflow_dispatch'}
            or run.get('status') != 'completed' or run.get('conclusion') != 'success'
            or not re.fullmatch('[0-9a-f]{40}', run.get('head_sha', ''))):
        raise ValueError('Expected a successful team main publication run.')
    steps = [(j, s) for j in jobs.get('jobs', []) for s in j.get('steps', [])
             if s.get('name') == 'Publish reviewed main image to Harbor']
    if len(steps) != 1 or any(x.get('conclusion') != 'success' for x in steps[0]):
        raise ValueError('Actual image publication step must have succeeded.')
    references = set(re.findall(r'Published: (harbor\.skala-gj\.com/g1-3/' + service
                                + r'@sha256:[0-9a-f]{64})\b', logs))
    if len(references) != 1:
        raise ValueError('Expected exactly one published service digest.')
    if not all(isinstance(run.get(k), int) and run[k] > 0 for k in ['id', 'run_attempt']):
        raise ValueError('Invalid run identity.')
    return {'service': service, 'source_sha': run['head_sha'], 'run_id': run['id'],
            'run_attempt': run['run_attempt'], 'reference': references.pop(),
            'run_url': f"https://github.com/{REPOSITORY}/actions/runs/{run['id']}"}


def published_image(service, run_id, main_sha):
    path = f'repos/{REPOSITORY}/actions/runs/{run_id}'
    run = json.loads(read_tool(['gh', 'api', path]))
    jobs = json.loads(read_tool(['gh', 'api', path + '/jobs']))
    record = publication(service, run, jobs, read_tool([
        'gh', 'run', 'view', str(run_id), '--repo', REPOSITORY, '--log']))
    result = subprocess.run(['git', 'diff', '--quiet', record['source_sha'], main_sha,
                             '--', *INPUTS[service]], cwd=ROOT, capture_output=True)
    if result.returncode:
        raise ValueError('Published service build inputs differ from selected main or commit is unavailable.')
    manifest = json.loads(read_tool(['docker', 'manifest', 'inspect', record['reference']]))
    if manifest.get('schemaVersion') != 2:
        raise ValueError('Registry manifest could not be verified.')
    return {**record, 'registry_verified': True, 'matches_main_inputs': main_sha}


def write_new(path, content):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as out:
        out.write(content)


def create_review(output, images, main_sha):
    if set(images) != set(INPUTS) or not re.fullmatch('[0-9a-f]{40}', main_sha):
        raise ValueError('Both service images and an explicit main baseline are required.')
    for service, record in images.items():
        if (record.get('registry_verified') is not True or not re.fullmatch(
                r'harbor\.skala-gj\.com/g1-3/' + service + r'@sha256:[0-9a-f]{64}', record['reference'])):
            raise ValueError('Use verified immutable team images only.')
    output.mkdir(mode=0o700, parents=False, exist_ok=False)
    sources = {'frontend': PRODUCT / 'frontend.yaml.example',
               'backend': ROOT / 'infra/k8s/backend.yaml.example',
               'ingress': PRODUCT / 'ingress.yaml.example'}
    for service, source in sources.items():
        body = source.read_text().replace('REPLACE_WITH_PROVIDED_NAMESPACE', 'g1-3')
        if service == 'frontend':
            body = body.replace('harbor.skala-gj.com/g1-3/frontend:REPLACE_WITH_COMMIT_TAG',
                                images[service]['reference'])
        elif service == 'backend':
            body = body.replace('REPLACE_WITH_REGISTRY_IMAGE_AT_SHA256_DIGEST', images[service]['reference'])
            body = body.replace('  replicas: 1\n', '  replicas: 0\n')
        if 'REPLACE_WITH' in body:
            raise ValueError('Review contains unresolved placeholders.')
        write_new(output / (service + '.yaml'), body)
    kustomization = {'apiVersion': 'kustomize.config.k8s.io/v1beta1', 'kind': 'Kustomization',
                     'namespace': 'g1-3', 'resources': [s + '.yaml' for s in sources],
                     'replicas': [{'name': 'cellsure-' + s, 'count': 0} for s in images],
                     'patches': [{'target': {'kind': 'Deployment', 'name': 'cellsure-backend'},
                                  'patch': product_patch()}]}
    write_new(output / 'kustomization.yaml', json.dumps(kustomization, indent=2) + '\n')
    review = {'status': 'REVIEW_ONLY', 'created_at': datetime.now(timezone.utc).isoformat(),
              'main_baseline': main_sha, 'images': images, 'kustomization': kustomization,
              'blockers': ['Operational DB first-start/backup approval', 'Verify BE Pod probes after rollout',
                           'S3 integration before business uploads', 'GitOps revision and manual deployment approval']}
    write_new(output / 'release.json', json.dumps(review, indent=2) + '\n')
    write_new(output / 'PR_BODY.md', review_body(images, main_sha))
    return review


def product_patch():
    template = (PRODUCT / 'kustomization.yaml.example').read_text()
    marker = '    patch: |-\n'
    if template.count(marker) != 1:
        raise ValueError('Product sizing patch has changed; review the generator.')
    lines = template.split(marker, 1)[1].splitlines()
    if not lines or any(line and not line.startswith('      ') for line in lines):
        raise ValueError('Unexpected product sizing patch format.')
    return '\n'.join(line[6:] for line in lines)


def review_body(images, main_sha):
    rows = '\n'.join(f"| {s} | `{r['source_sha']}` | `{r['reference']}` | {r['run_url']} |"
                     for s, r in images.items())
    return f'''# CELL-24 / CELL-123 배포 변경안

기준 main: {main_sha}. 성공한 main 게시와 서비스별 빌드 입력 동일성·registry manifest를 확인했다.
두 서비스의 source SHA가 달라도 해당 서비스의 코드/빌드 입력이 같으면 기존 이미지를 재사용한다.

| 서비스 | 게시 소스 | 불변 이미지 | CI 근거 |
| --- | --- | --- | --- |
{rows}

## 검증 및 범위

- FE/BE replicas=0인 로컬 검토본이다. 생성기가 Git commit/push/PR/Argo sync를 하지 않는다.
- Secret은 기존 참조만 사용한다. 실제 인증값·업무 데이터·원문 CI 로그는 포함하지 않는다.
- 실제 배포 전 RDS/Flyway/백업, BE 이미지의 헬스 API 포함 여부, S3 연결, quota, GitOps 경로/리뷰를 확인한다.
- 단순 이미지 이전 버전 복귀는 DB 스키마·데이터 복구를 대신하지 않는다.
- 다음 단계에서 kubectl kustomize 렌더 결과와 기존 셀슈어 배포 준비 조건을 검토한다.

요구사항: FR-M8-01·02·05, NFR-11. 운영 목표 수치는 미결 상태를 유지한다.
'''


def render_review(output, images, main_sha):
    with tempfile.TemporaryDirectory(prefix='.release-review-', dir=output.parent) as directory:
        draft = Path(directory) / 'review'
        create_review(draft, images, main_sha)
        rendered = read_tool(['kubectl', 'kustomize', str(draft)])
        if not rendered.strip() or 'REPLACE_WITH' in rendered:
            raise ValueError('Incomplete rendered configuration.')
        write_new(draft / 'rendered.yaml', rendered)
        output.mkdir(mode=0o700)
        try:
            draft.replace(output)
        except OSError:
            output.rmdir()
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frontend-run', type=int, required=True)
    parser.add_argument('--backend-run', type=int, required=True)
    parser.add_argument('--output', type=Path, required=True, help='New local directory; parent must exist.')
    args = parser.parse_args()
    try:
        main_sha = json.loads(read_tool(['gh', 'api', f'repos/{REPOSITORY}/commits/main']))['sha']
        if not re.fullmatch('[0-9a-f]{40}', main_sha):
            raise ValueError('Invalid main revision.')
        images = {s: published_image(s, getattr(args, s + '_run'), main_sha) for s in INPUTS}
        again = json.loads(read_tool(['gh', 'api', f'repos/{REPOSITORY}/commits/main']))['sha']
        if again != main_sha:
            raise ValueError('Main changed during review; no candidate selected.')
        render_review(args.output, images, main_sha)
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        parser.exit(2, 'Review unavailable; check run eligibility, current source, registry access and new output path.\n')
    print('REVIEW_ONLY candidate and PR text generated; no Git or cluster changes performed.')


if __name__ == '__main__':
    main()
