"""AX 시연용 개발 DB 준비: I01 통합검증 세트를 체크포인트 07까지 올린다.

07 직후 상태: A는 1월·2월 승인, B는 1월 승인 + 2월 갭본(갭 1건) 검토 대기.
부서 Agent가 B의 갭에 소명을 쓰는 데서 시연이 시작된다.

I01 세트(팀 내부 전용, Git 금지)는 노션 '데이터' 페이지에서 받아 레포 밖에 둔다.
사용: python scripts/setup_demo.py <I01 폴더> --planner 1361 --org-a 1363 --org-b 1364
전제: dev_seed.sql을 -v open_month=2026-02-01로 넣은 빈 개발 DB(2월 회차가 열려 있어야 업로드됨), BE를 CELLSURE_DEV_USER_HEADER=true로 실행.
"""

import argparse
import json
import sys
import uuid
from pathlib import Path
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener

BASE = "http://localhost:8080/api/v1"
# BE는 csrf.spa()라 POST에 XSRF-TOKEN 쿠키 값을 X-XSRF-TOKEN 헤더로 같이 보내야 한다.
JAR = CookieJar()
OPENER = build_opener(HTTPCookieProcessor(JAR))


def xsrf():
    return next((c.value for c in JAR if c.name == "XSRF-TOKEN"), None)


def call(method, path, user, body=None, files=None):
    headers = {"X-User-Id": str(user)}
    if method != "GET":
        if xsrf() is None:
            OPENER.open(Request(BASE + "/me", headers=headers)).read()
        headers["X-XSRF-TOKEN"] = xsrf()
    data = None
    if files is not None:
        boundary = uuid.uuid4().hex
        parts = []
        for name, value in body.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
        for name, path_ in files.items():
            parts.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{path_.name}"\r\n'
                f"Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\r\n\r\n".encode()
                + path_.read_bytes() + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        data = b"".join(parts)
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    try:
        with OPENER.open(Request(BASE + path, data=data, headers=headers, method=method)) as r:
            return json.load(r)["data"]
    except HTTPError as e:
        sys.exit(f"{method} {path} 실패 {e.code}: {e.read().decode()[:300]}")


def ledger_of(planner, org_label):
    ledgers = call("GET", "/ledgers?ledger_planning_year=2026", planner)
    return next(l for l in ledgers if l["ledger_name"].startswith(org_label))


def upload(user, ledger, template, file, month, target=None):
    form = {"ledger_id": ledger, "template_id": template, "document_version_actual_through_month": month}
    if target:
        form["cycle_target_id"] = target
    res = call("POST", "/uploads", user, form, {"file": file})
    version = res["version"]
    print(f"  업로드 {file.name} → version {version['document_version_id']} ({version.get('document_version_workflow_status')})")
    return version["document_version_id"], res["parse_run"]["parse_run_id"]


def row_version(planner, ledger, version_id):
    lineage = call("GET", f"/ledgers/{ledger}/lineage", planner)
    for v in lineage["versions"]:
        if str(v["document_version_id"]) == str(version_id):
            return v["document_version_row_version"]
    sys.exit(f"버전 {version_id}를 계보에서 못 찾음")


def approve(planner, ledger, version_id, run_id):
    body = {"parse_run_id": run_id, "document_version_row_version": row_version(planner, ledger, version_id)}
    call("POST", f"/versions/{version_id}/approvals", planner, body)
    print(f"  승인 version {version_id}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("data_dir", type=Path)
    p.add_argument("--planner", required=True)
    p.add_argument("--org-a", required=True)
    p.add_argument("--org-b", required=True)
    p.add_argument("--start", default="01", choices=["01", "03", "05", "07"], help="중간에 멈췄을 때 이어 갈 체크포인트")
    a = p.parse_args()
    f = lambda name: a.data_dir / f"합성_첨부1_{name}.xlsx"

    template = next(t for t in call("GET", "/templates", a.planner) if t["template_key"] == "ATTACHMENT_1")["template_id"]
    la, lb = ledger_of(a.planner, "조직A"), ledger_of(a.planner, "조직B")
    cycle = next(c for c in call("GET", "/cycles", a.planner)
                 if c["collection_cycle_collection_month"].startswith("2026-02"))["collection_cycle_id"]
    targets = {s["target"]["ledger_id"]: s["target"]["cycle_target_id"]
               for s in call("GET", f"/submissions?collection_cycle_id={cycle}", a.planner)}

    if a.start <= "01":
        print("01~02 A 1월 기준선")
        v, r = upload(a.org_a, la["ledger_id"], template, f("조직A_2026-01"), 1)
        approve(a.planner, la["ledger_id"], v, r)
    if a.start <= "03":
        print("03~04 B 1월 기준선")
        v, r = upload(a.org_b, lb["ledger_id"], template, f("조직B_2026-01"), 1)
        approve(a.planner, lb["ledger_id"], v, r)
    if a.start <= "05":
        print("05~06 A 2월 정상본")
        v, r = upload(a.org_a, la["ledger_id"], template, f("조직A_2026-02_정상"), 2, targets[la["ledger_id"]])
        approve(a.planner, la["ledger_id"], v, r)
    print("07 B 2월 갭본 (검토 대기로 둔다)")
    v, _ = upload(a.org_b, lb["ledger_id"], template, f("조직B_2026-02_갭"), 2, targets[lb["ledger_id"]])
    gaps = call("GET", f"/versions/{v}/gaps", a.org_b)["gaps"]
    print(f"  B 2월 갭 {len(gaps)}건 (기대 1건), version {v}, 2월 회차 {cycle}")


if __name__ == "__main__":
    main()
