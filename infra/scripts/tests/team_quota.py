"""팀 네임스페이스 g1-3 쿼터(team-quota)와 FE·BE 롤링 중 사용량. 매니페스트 시험이 함께 쓴다.

값을 바꿀 때는 `kubectl -n g1-3 describe quota team-quota`로 다시 조회하고
infra/docs/deployment-operations.md "배포 전에 확인할 팀 쿼터" 표도 같이 고친다.
"""

# 2026-12-02 조회: requests 4 CPU / 16Gi, limits 8 CPU / 32Gi (11/20의 2배)
HARD = {('requests', 'cpu'): 4000, ('requests', 'memory'): 16384,
        ('limits', 'cpu'): 8000, ('limits', 'memory'): 32768}
# FE·BE에 롤링 새 Pod가 각각 1개 붙고 PostgreSQL을 포함한 값(11/20 대조, 12/2 재확인)
FE_BE_ROLLING = {('requests', 'cpu'): 900, ('requests', 'memory'): 2176,
                 ('limits', 'cpu'): 2300, ('limits', 'memory'): 3328}


def amount(text):
    """'100m' → 100(millicores), '384Mi' → 384(MiB)."""
    return int(text[:-1]) if text.endswith('m') else int(text[:-2])


def headroom(containers):
    """FE·BE 롤링과 주어진 컨테이너를 더한 뒤 남는 양. 음수면 쿼터 초과."""
    return {key: HARD[key] - FE_BE_ROLLING[key] - sum(amount(c['resources'][key[0]][key[1]]) for c in containers)
            for key in HARD}
