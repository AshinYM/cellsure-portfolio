"""PM 시연 시나리오(기획서 11.2)용 파일 세트: 조직 3곳 × (v1, v2) + 반려 조직의 재제출본.

  v1  = 연초 기준선으로 승인하는 버전 (8월 마감)
  v2  = 한 달 회차 회신 (9월 마감, 갭·대조군·오류 사례 포함)
  v2r = 반려 뒤 재제출본 (v2에서 오류 사례만 고침, 갭은 그대로)
"""

ORGS = ("조직A", "조직B", "조직C")      # 조직A=첫 사업부(기존 v1·v2와 같은 것)
RESUBMIT_ORG = "조직B"                  # 반려 -> 재제출 시연 조직


def file_name(org, ver):
    return f"합성_첨부1_{org}_{ver}.xlsx"


def file_plan():
    """(조직, 버전) 목록: 7개"""
    plan = []
    for org in ORGS:
        plan += [(org, "v1"), (org, "v2")]
        if org == RESUBMIT_ORG:
            plan.append((org, "v2r"))
    return plan


def resubmit(v2):
    """v2에서 오류 사례(P열 입력, 팀Code 오입력, 확정값 변동)를 고친 새 dict. 갭 후보·대조군은 그대로."""
    vals = {s: [{b: dict(m) for b, m in ln.items()} for ln in v2["vals"][s]] for s in v2["vals"]}
    fx = v2["fixed"]
    vals[fx["sheet"]][fx["i"]][fx["blk"]][fx["m"]] = fx["old"]
    return {**v2, "ver": "v2r", "vals": vals, "p_cell": None, "team_override": None, "fixed": None}


def org_versions(org, v1, v2):
    """한 조직의 버전 dict 목록(파일 이름 포함)"""
    out = [{**v1, "file": file_name(org, "v1")}, {**v2, "file": file_name(org, "v2")}]
    if org == RESUBMIT_ORG:
        out.append({**resubmit(v2), "file": file_name(org, "v2r")})
    return out
