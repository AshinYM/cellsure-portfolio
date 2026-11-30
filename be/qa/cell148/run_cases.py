from datetime import datetime, timezone
from http.cookies import SimpleCookie
import hashlib
import platform
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import time
from urllib.error import URLError
from urllib.request import Request, ProxyHandler, build_opener

LAB = Path(__file__).resolve().parent
ROOT = Path.cwd()
IMAGE = os.environ["QA_RUNTIME_IMAGE"]
RUN = "cell148-lab-" + secrets.token_hex(4)
DB, APP, NET = (f"{RUN}-{item}" for item in ("db", "be", "net"))
ENV = dict(os.environ)
ENV["POSTGRES_PASSWORD"] = ENV["DB_PASSWORD"] = secrets.token_hex(18)
ENV["NO_PROXY"] = ENV["no_proxy"] = "127.0.0.1,localhost"
opener = build_opener(ProxyHandler({}))
summary = {"image": IMAGE, "cases": [], "started": datetime.now(timezone.utc).isoformat()}
created = []

def docker(*args, data=None, timeout=60):
    return subprocess.run(["docker", *args], input=data, capture_output=True, text=True, env=ENV, timeout=timeout)

def checked(*args, stage, data=None, timeout=60):
    result = docker(*args, data=data, timeout=timeout)
    if result.returncode:
        details = [word for word in ("Cannot connect", "port is already allocated", "not found",
                                    "permission denied", "error during connect", "no space left")
                   if word in result.stderr]
        hint = f" ({', '.join(details)})" if details else ""
        raise RuntimeError(f"{stage} failed with exit {result.returncode}{hint}")
    return result.stdout.strip()

def until(test, timeout, stage):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = test()
        if value:
            return value
        time.sleep(1)
    raise RuntimeError(f"{stage} timed out")

def app_state():
    result = checked("inspect", "--format", "{{json .State}}", APP, stage="read container state")
    state = json.loads(result)
    return {k: state[k] for k in ("Running", "OOMKilled", "ExitCode")}

def peak():
    result = docker("exec", APP, "cat", "/sys/fs/cgroup/memory.peak", timeout=8)
    value = result.stdout.strip()
    return int(value) if result.returncode == 0 and value.isdigit() else None

def probe(base):
    state = app_state()
    if not state["Running"]:
        raise RuntimeError(f"backend exited during startup: {state}")
    try:
        with opener.open(f"{base}/actuator/health/readiness", timeout=2) as response:
            return response.status == 200
    except (URLError, TimeoutError, ConnectionError):
        return False

def postgres(query, *extra, timeout=30):
    return checked("exec", "-i", DB, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                   "-U", "qa_local", "-d", "cellsure", *extra, stage="local PostgreSQL", data=query, timeout=timeout)

def seed(organization_key):
    layout = (ROOT / "be/cellsure/src/main/resources/template-layouts/attachment1.json").read_text()
    seed_sql = (ROOT / "be/cellsure/db/seed/dev_seed.sql").read_text()
    postgres(seed_sql, "-v", f"layout={layout}", "-v", f"org_c={organization_key}")

def identity(subject):
    identifying_query = """
SELECT u.app_user_id, l.ledger_id, l.template_id
FROM app_users u
JOIN organization_members m USING (app_user_id)
JOIN ledgers l USING (organization_id)
WHERE u.app_user_oauth_subject = :'synthetic_subject';
"""
    ids = postgres(identifying_query, "-v", f"synthetic_subject={subject}")
    if not re.fullmatch(r"[0-9]+\|[0-9]+\|[0-9]+", ids):
        raise RuntimeError("invalid local seed identity")
    return ids.split("|")

def csrf_cookie(base, actor):
    request = Request(base + "/api/v1/me", headers={"X-User-Id": actor})
    with opener.open(request, timeout=10) as response:
        if response.status != 200:
            raise RuntimeError("local authentication failed")
        found = SimpleCookie()
        for header in response.headers.get_all("Set-Cookie", []):
            found.load(header)
        if "XSRF-TOKEN" not in found:
            raise RuntimeError("local CSRF cookie missing")
        return found["XSRF-TOKEN"].value

def case(base, ids, file, expected, barrier=None):
    actor, ledger, template = ids
    token = csrf_cookie(base, actor)
    with tempfile.TemporaryDirectory() as directory:
        destination = Path(directory) / "response.json"
        command = ["curl", "--silent", "--show-error", "--noproxy", "*", "--max-time", "75",
                   "--output", str(destination), "--write-out", "%{http_code}",
                   "--header", f"X-User-Id:{actor}", "--header", f"Cookie:XSRF-TOKEN={token}",
                   "--header", f"X-XSRF-TOKEN:{token}", "--form", f"ledger_id={ledger}",
                   "--form", f"template_id={template}", "--form", f"file=@{file}", base + "/api/v1/uploads"]
        if barrier:
            barrier.wait(timeout=15)
        started = time.monotonic()
        reply = subprocess.run(command, capture_output=True, text=True, timeout=80)
        finished = time.monotonic()
        status = int(reply.stdout) if reply.stdout.isdecimal() else 0
        try:
            body = json.loads(destination.read_bytes())
        except (OSError, ValueError):
            body = {}
    error = body.get("error") or {}
    labels = {
        "code": error.get("code"),
        "outside": any(d.get("issue_type") == "OUTSIDE_INPUT_CELL" for d in error.get("details") or []),
        "limit": "허용 크기" in (error.get("message") or ""),
    }
    expected_status, expected_code = expected
    passed = (status, labels["code"]) == expected
    if expected_code == "UPLOAD_BLOCKED":
        passed = passed and labels["outside"]
    if expected_status == 400:
        passed = passed and labels["limit"]
    return {"file":file.name, "status":status, **labels, "started":started, "finished":finished,
            "duration":round(finished-started, 2), "success":passed and reply.returncode == 0}

def start_db():
    checked("network", "create", "--label", f"cellsure.local.qa={RUN}", NET,
            stage="create isolated network")
    created.append(("network", NET))
    checked("run", "-d", "--pull=never", "--name", DB, "--network", NET,
            "--label", f"cellsure.local.qa={RUN}", "--memory=384m", "--memory-swap=384m",
            "--env", "POSTGRES_PASSWORD", "--env", "POSTGRES_USER=qa_local",
            "--env", "POSTGRES_DB=cellsure", os.environ.get("QA_POSTGRES_IMAGE", "postgres:18-bookworm"), stage="start local DB")
    created.append(("container", DB))
    until(lambda: docker("exec", DB, "pg_isready", "-h", "127.0.0.1", "-U", "qa_local", "-d",
                         "cellsure").returncode == 0, 40, "local DB TCP")

def start_app(name, jar):
    global APP
    APP = f"{RUN}-{name}"
    args = ["run", "-d", "--pull=never", "--name", APP, "--network", NET, "--label", f"cellsure.local.qa={RUN}",
            "--platform", "linux/amd64", "--memory=1g", "--memory-swap=1g", "--cpus=.7", "--read-only",
            "--volume", "/tmp", "--cap-drop=ALL", "--security-opt", "no-new-privileges",
            "--publish", "127.0.0.1::8080", "--env", "DB_PASSWORD", "--env", f"DB_HOST={DB}",
            "--env", "DB_USERNAME=qa_local", "--env", "DB_NAME=cellsure",
            "--env", "CELLSURE_DEV_USER_HEADER=true", "--env", "SESSION_COOKIE_SECURE=false",
            "--env", "CELLSURE_REMINDER_ENABLED=false"]
    if jar is not None:
        args += ["--mount", f"type=bind,src={jar},dst=/app/app.jar,readonly"]
    checked(*args, IMAGE, stage="start isolated backend")
    created.append(("container", APP))
    image_and_limit = checked("inspect", "--format", "{{.Image}}|{{.HostConfig.Memory}}|{{.HostConfig.NanoCpus}}",
                              APP, stage="check runtime image and limits")
    assert image_and_limit == f"{IMAGE}|1073741824|700000000"
    jar_sum = checked("exec", APP, "sha256sum", "/app/app.jar", stage="identify active application JAR").split()[0]
    assert re.fullmatch(r"[a-f0-9]{64}", jar_sum)
    port = checked("port", APP, "8080/tcp", stage="read loopback port")
    assert re.fullmatch(r"127\.0\.0\.1:[0-9]+", port)
    base = "http://" + port
    until(lambda: probe(base), 105, "backend readiness")
    return base, jar_sum

def remove_app():
    checked("rm", "-fv", APP, stage="remove comparison backend")
    created.remove(("container", APP))

def write_summary():
    target = LAB / "native-qa-result.json"
    target.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    target.chmod(0o600)

def counts():
    return postgres("SELECT count(*) FROM document_versions; SELECT count(*) FROM file_assets;").splitlines()

def verify_source(base, actor, version, sha):
    request = Request(f"{base}/api/v1/versions/{version}/source", headers={"X-User-Id":actor})
    with opener.open(request, timeout=15) as response:
        assert response.status == 200
        assert hashlib.file_digest(response, "sha256").hexdigest() == sha

def no_staged_files():
    files = checked("exec", APP, "find", "/tmp", "-maxdepth", "1",
                    "-name", "cellsure-upload-*", stage="check staged upload cleanup")
    assert not files, "upload staging file remained"


def db_results():
    result = postgres("""
SELECT v.document_version_id, f.file_asset_sha256, f.file_asset_size_bytes,
       p.parse_run_candidate_cell_count, p.parse_run_recognized_cell_count, p.parse_run_status,
       (SELECT count(*) FROM audit_events e WHERE e.audit_event_action='VERSION_UPLOADED'
          AND e.audit_event_target_key=v.document_version_id::text)
FROM document_versions v JOIN file_assets f USING (file_asset_id)
JOIN parse_runs p USING (document_version_id) ORDER BY v.document_version_id;
""")
    return {row.split("|")[0]: row.split("|")[1:] for row in result.splitlines()}


def memory_events():
    result = checked("exec", APP, "cat", "/sys/fs/cgroup/memory.events", stage="read memory events")
    return {key:int(value) for key,value in (row.split() for row in result.splitlines())}


def group(name, actor, files, applications_started):
    base, image_jar = start_app(name, Path(os.environ["QA_JAR"]).resolve() if os.environ.get("QA_JAR") else None)
    summary["jar_sha256"] = image_jar
    if not applications_started:
        seed("ORG-C")
    ids = identity(actor)
    warmup = case(base, ids, FIXTURES / "qa-warmup.xlsx", (422, "UPLOAD_BLOCKED"))
    if not warmup["success"]:
        raise RuntimeError(f"check workbook expected E24, received HTTP {warmup['status']} {warmup['code']}")
    group_ = {"name":name,"peak_before_bytes":peak(),"rounds":[]}
    summary["groups"].append(group_)
    for fileset in files:
        before = db_results()
        snapshots = list(map(int, counts()))
        if len(fileset)==1:
            filename, expected = fileset[0]
            results = [case(base, ids, FIXTURES / filename, expected)]
        else:
            barrier = threading.Barrier(len(fileset))
            with ThreadPoolExecutor(max_workers=len(fileset)) as pool:
                pending = [pool.submit(case, base, ids, FIXTURES / filename, expected, barrier)
                           for filename,expected in fileset]
                results = [job.result() for job in pending]
        state = app_state()
        new = {key:value for key,value in db_results().items() if key not in before}
        expected_count = sum(item[1][0] == 201 for item in fileset)
        correct_counts = [int(n)-m for n,m in zip(counts(),snapshots)] == [expected_count,expected_count]
        checked_assets = False
        if state["Running"]:
            expected_metadata = [SHA, str(NORMAL.stat().st_size), "2064", "2064", "SUCCEEDED", "1"]
            checked_assets = correct_counts and len(new) == expected_count and all(
                data == expected_metadata for data in new.values())
            if checked_assets:
                for version in new:
                    verify_source(base, ids[0], version, SHA)
            no_staged_files()
        overlap = round(min(x["finished"] for x in results)-max(x["started"] for x in results), 2)
        record = {"cases":results,"container":state,"memory_peak_bytes":peak(),
                  "events":memory_events() if state["Running"] else None,
                  "client_overlap_seconds":overlap if len(results)>1 else None,
                  "versions_created":len(new),"metadata_and_downloads_match":checked_assets,
                  "pass":checked_assets and all(r["success"] for r in results) and
                         (len(results)==1 or overlap>0) and not state["OOMKilled"]}
        group_["rounds"].append(record)
        print(json.dumps({"group":name, "result":record}, ensure_ascii=False), flush=True)
        write_summary()
        if not state["Running"]:
            break
    remove_app()

FIXTURES = LAB / "fixtures"
NORMAL = FIXTURES / "qa-valid.xlsx"
with NORMAL.open("rb") as content:
    SHA = hashlib.file_digest(content, "sha256").hexdigest()
summary.update({"host_arch":platform.machine(),"groups":[]})
valid = (NORMAL.name, (201, None))
near = ("qa-near-limit.xlsx", (422, "UPLOAD_BLOCKED"))
limit = ("qa-limit.xlsx", (400, "INVALID_REQUEST"))
plan = [("sequential", [[limit], [valid], [near], [valid]]),
        ("valid-pair", [[valid, valid]]),
        ("mixed-pair", [[valid, near]]),
        ("boundary-pair", [[near, near]])]
if os.environ.get("QA_PREFLIGHT") == "1":
    plan = [("preflight", [[limit], [valid], [near]])]
try:
    start_db()
    for index,(name, cases) in enumerate(plan):
        print(f"starting {name}", flush=True)
        group(name, "dev-org-c", cases, index>0)
except Exception as error:
    summary["error"] = {"type":type(error).__name__,
                        "stage":str(error) if isinstance(error, (RuntimeError, AssertionError)) else None}
    print(summary["error"], flush=True)
finally:
    for kind, name in reversed(created):
        result = docker("rm", "-fv", name) if kind == "container" else docker("network", "rm", name)
        if result.returncode:
            print(f"cleanup pending for tagged resource {name}", flush=True)
    write_summary()

if "error" in summary or len(summary["groups"])!=len(plan) or not all(
    len(group_["rounds"])==len(cases) and all(x["pass"] for x in group_["rounds"])
    for group_,(_,cases) in zip(summary["groups"],plan)
):
    raise SystemExit(1)
