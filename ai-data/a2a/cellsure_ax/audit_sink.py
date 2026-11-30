"""감사 기록 추가 전용 저장소와 외부 내보내기 훅(PingPong F5, 11/27 PM: 감사는 고객사 기준).

Gateway(gateway.jsonl)·사내 MCP(mcp_audit.jsonl)·알림 MCP(notify_audit.jsonl)가 남기던 감사 기록을
같은 저장소에 한 줄씩 더 쌓는다. 기존 JSONL은 개발자가 바로 열어 보는 용도로 그대로 둔다.
내용은 기존 원칙대로 프롬프트·본문·주소가 없는 메타데이터뿐이다(여기서 더 넣지 않는다).

- 저장: 표준 sqlite3(C2 저장소 store.py와 같은 방식, 호출마다 연결). AX_AUDIT_DB=var/audit.db(기본)
  - 추가 전용: UPDATE·DELETE는 트리거가 막는다(RAISE ABORT).
  - 변조 발견: 줄마다 앞 줄의 해시를 이어 붙인 SHA-256 사슬. verify()가 깨진 첫 위치를 알려 준다.
    DB 파일을 직접 여는 사람은 트리거를 지울 수 있으므로 사슬은 '막기'가 아니라 '알아채기'다.
    진짜 불변은 아래 S3 Object Lock·고객사 SIEM이 맡는다.
- 내보내기(고객사 IT가 연동): 저장소를 읽어 아직 안 내보낸 줄을 묶음으로 보낸다. 성공해야 위치(커서)가 옮겨 간다.
  AX_AUDIT_EXPORT=file(기본) | siem | s3
  - file : AX_AUDIT_EXPORT_PATH(기본 var/audit_export.jsonl)에 한 줄씩 덧붙인다
  - siem : AX_AUDIT_SIEM_URL로 {"events":[…]}를 POST. AX_AUDIT_SIEM_TOKEN이 있으면 Bearer
  - s3   : AX_AUDIT_S3_BUCKET(필수)·AX_AUDIT_S3_PREFIX·AX_AUDIT_S3_RETENTION_DAYS(기본 1825)·
           AX_AUDIT_S3_LOCK_MODE(COMPLIANCE|GOVERNANCE, 기본 COMPLIANCE). 묶음마다 객체 하나, Object Lock 보존 기간을 건다.
           boto3가 필요하다(이미지에 넣을 때 고객사와 정한다. requirements.txt에는 넣지 않았다)
  실제 SIEM·S3 연동과 보관 기간은 고객사 IT가 정한다. 이 코드는 인터페이스와 시험된 형식까지다.

실행: python -m cellsure_ax.audit_sink export [--once] [--interval 60]
      python -m cellsure_ax.audit_sink verify
"""

import argparse
import hashlib
import json
import logging
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

log = logging.getLogger(__name__)

VAR = Path(__file__).resolve().parent.parent / "var"
DEFAULT_DB = VAR / "audit.db"
DEFAULT_EXPORT_PATH = VAR / "audit_export.jsonl"
DEFAULT_BATCH = 500
DEFAULT_RETENTION_DAYS = 1825   # 5년. 고객사가 바꾼다
GENESIS = "0" * 64

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS audit_events (seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, "
    "source TEXT NOT NULL, entry TEXT NOT NULL, prev_hash TEXT NOT NULL, hash TEXT NOT NULL)",
    "CREATE TRIGGER IF NOT EXISTS audit_events_no_update BEFORE UPDATE ON audit_events "
    "BEGIN SELECT RAISE(ABORT, 'audit_events is append-only'); END",
    "CREATE TRIGGER IF NOT EXISTS audit_events_no_delete BEFORE DELETE ON audit_events "
    "BEGIN SELECT RAISE(ABORT, 'audit_events is append-only'); END",
    # 내보낸 위치는 감사 기록이 아니라 운영 상태라 따로 둔다(고쳐도 되는 표)
    "CREATE TABLE IF NOT EXISTS audit_export_state (id INTEGER PRIMARY KEY CHECK (id = 1), exported_seq INTEGER NOT NULL)",
)


class ExportError(Exception):
    """내보내기 한 번이 실패했다. 위치를 옮기지 않으니 다음 주기에 같은 줄부터 다시 보낸다."""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _canonical(entry):
    return json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hash(prev_hash, at, source, entry_text):
    return hashlib.sha256("\n".join((prev_hash, at, source, entry_text)).encode()).hexdigest()


class AuditStore:
    """sqlite 추가 전용 저장소. 연결은 호출마다 연다(게이트웨이·MCP·알림이 같은 파일을 쓴다)."""

    def __init__(self, path=DEFAULT_DB):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            for statement in SCHEMA:
                conn.execute(statement)

    def _conn(self):
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)   # 거래는 직접 연다
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def append(self, source, entry):
        """한 줄 추가하고 순번을 돌려준다. 앞 줄 해시를 읽어 잇는 일이 한 거래라 동시에 써도 사슬이 갈라지지 않는다."""
        at, text = _now(), _canonical(entry)
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            last = conn.execute("SELECT hash FROM audit_events ORDER BY seq DESC LIMIT 1").fetchone()
            prev = last["hash"] if last else GENESIS
            cur = conn.execute("INSERT INTO audit_events (at, source, entry, prev_hash, hash) VALUES (?, ?, ?, ?, ?)",
                               (at, source, text, prev, _hash(prev, at, source, text)))
            conn.execute("COMMIT")
            return cur.lastrowid
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    @staticmethod
    def _row(r):
        return {"seq": r["seq"], "at": r["at"], "source": r["source"], "entry": json.loads(r["entry"]),
                "hash": r["hash"]}

    def read_after(self, seq, limit=DEFAULT_BATCH):
        conn = self._conn()
        try:
            rows = conn.execute("SELECT * FROM audit_events WHERE seq > ? ORDER BY seq LIMIT ?", (seq, limit)).fetchall()
        finally:
            conn.close()
        return [self._row(r) for r in rows]

    def verify(self):
        """해시 사슬 검사. 이상이 없으면 None, 깨졌으면 처음 이상한 순번."""
        conn = self._conn()
        try:
            prev = GENESIS
            for r in conn.execute("SELECT * FROM audit_events ORDER BY seq"):
                if r["prev_hash"] != prev or r["hash"] != _hash(prev, r["at"], r["source"], r["entry"]):
                    return r["seq"]
                prev = r["hash"]
        finally:
            conn.close()
        return None

    def exported_upto(self):
        conn = self._conn()
        try:
            row = conn.execute("SELECT exported_seq FROM audit_export_state WHERE id = 1").fetchone()
        finally:
            conn.close()
        return row["exported_seq"] if row else 0

    def mark_exported(self, seq):
        conn = self._conn()
        try:
            conn.execute("INSERT INTO audit_export_state (id, exported_seq) VALUES (1, ?) "
                         "ON CONFLICT(id) DO UPDATE SET exported_seq = excluded.exported_seq", (seq,))
        finally:
            conn.close()


# ---- 내보내기 ---------------------------------------------------------------------

def _lines(events):
    return "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events)


class FileExporter:
    """기본. 파일에 한 줄씩 덧붙인다(사이드카·로그 수집기가 가져가거나 개발에서 눈으로 본다)."""

    def __init__(self, path=DEFAULT_EXPORT_PATH):
        self.path = Path(path)

    def send(self, events):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(_lines(events))
        except OSError as e:
            raise ExportError(f"파일 쓰기 실패: {e}") from e


def _http_post(url, body, headers):
    try:
        with urlopen(Request(url, data=body, headers=headers, method="POST"), timeout=20) as r:
            return r.status
    except OSError as e:   # HTTPError(4xx·5xx)·연결 실패·시간 초과
        return getattr(e, "code", None) or 0


class WebhookExporter:
    """SIEM 수집 주소로 JSON 묶음을 보낸다. 2xx가 아니면 실패."""

    def __init__(self, url, token=None, post=_http_post):
        self.url, self.token, self.post = url, token, post

    def send(self, events):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        status = self.post(self.url, json.dumps({"events": events}, ensure_ascii=False).encode(), headers)
        if not 200 <= status < 300:
            raise ExportError(f"SIEM 응답 {status}")


class S3ObjectLockExporter:
    """묶음마다 객체 하나를 올리고 Object Lock 보존 기간을 건다(WORM). 버킷은 Object Lock이 켜진 채 만들어져 있어야 한다."""

    def __init__(self, bucket, prefix="cellsure-ax-audit", retention_days=DEFAULT_RETENTION_DAYS, mode="COMPLIANCE",
                 client=None, clock=lambda: datetime.now(timezone.utc)):
        self.bucket, self.prefix, self.retention_days, self.mode = bucket, prefix.strip("/"), retention_days, mode
        self.client, self.clock = client, clock

    def _client(self):
        if self.client is None:
            try:
                import boto3
            except ImportError as e:
                raise ExportError("S3 내보내기에는 boto3가 필요합니다(이미지에 넣어 주세요).") from e
            self.client = boto3.client("s3")
        return self.client

    def send(self, events):
        key = f"{self.prefix}/{events[0]['seq']:012d}-{events[-1]['seq']:012d}.jsonl"
        try:
            self._client().put_object(
                Bucket=self.bucket, Key=key, Body=_lines(events).encode(), ContentType="application/x-ndjson",
                ObjectLockMode=self.mode, ObjectLockRetainUntilDate=self.clock() + timedelta(days=self.retention_days))
        except ExportError:
            raise
        except Exception as e:   # botocore 오류 종류가 많아 한곳에서 바꾼다. 위치를 옮기지 않으니 다시 시도된다
            raise ExportError(f"S3 업로드 실패: {type(e).__name__}") from e


def exporter_from_env(s3_client=None):
    kind = os.environ.get("AX_AUDIT_EXPORT", "file")
    if kind == "file":
        return FileExporter(os.environ.get("AX_AUDIT_EXPORT_PATH", DEFAULT_EXPORT_PATH))
    if kind == "siem":
        url = os.environ.get("AX_AUDIT_SIEM_URL")
        if not url:
            raise SystemExit("AX_AUDIT_EXPORT=siem에는 AX_AUDIT_SIEM_URL이 필요합니다.")
        return WebhookExporter(url, os.environ.get("AX_AUDIT_SIEM_TOKEN"))
    if kind == "s3":
        bucket = os.environ.get("AX_AUDIT_S3_BUCKET")
        if not bucket:
            raise SystemExit("AX_AUDIT_EXPORT=s3에는 AX_AUDIT_S3_BUCKET이 필요합니다.")
        return S3ObjectLockExporter(
            bucket, os.environ.get("AX_AUDIT_S3_PREFIX", "cellsure-ax-audit"),
            int(os.environ.get("AX_AUDIT_S3_RETENTION_DAYS", DEFAULT_RETENTION_DAYS)),
            os.environ.get("AX_AUDIT_S3_LOCK_MODE", "COMPLIANCE"), client=s3_client)
    raise SystemExit(f"AX_AUDIT_EXPORT은 file·siem·s3 중 하나입니다: {kind}")


def export_pending(store, exporter, batch=DEFAULT_BATCH, log=print):
    """아직 안 내보낸 줄을 묶음으로 보낸다. 한 묶음이 실패하면 거기서 멈추고 위치는 성공한 데까지만 옮긴다."""
    counts = {"exported": 0, "failed": 0}
    while True:
        events = store.read_after(store.exported_upto(), batch)
        if not events:
            return counts
        try:
            exporter.send(events)
        except ExportError as e:
            counts["failed"] = len(events)
            log(f"감사 기록 내보내기 실패({e}). 다음 주기에 순번 {events[0]['seq']}부터 다시")
            return counts
        store.mark_exported(events[-1]["seq"])
        counts["exported"] += len(events)


# ---- 호출 쪽 ----------------------------------------------------------------------

_store = None


def store():
    global _store
    if _store is None:
        _store = AuditStore(os.environ.get("AX_AUDIT_DB", DEFAULT_DB))
    return _store


def record(source, entry):
    """감사 한 줄을 저장소에 더한다. 저장이 안 돼도 본 업무(LLM 호출·알림)를 막지 않되 오류는 로그에 남긴다.
    shortcut: 저장 실패 때 보류했다 다시 쓰는 큐는 없다. 고객사가 '저장 실패 = 업무 중단'을 요구하면 여기서 예외를 올린다."""
    try:
        store().append(source, entry)
    except Exception as e:   # sqlite 오류·권한·디스크. 호출 쪽 업무는 계속한다
        log.error("감사 기록 저장 실패(%s): %s: %s", source, type(e).__name__, e)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--once", action="store_true")
    e.add_argument("--interval", type=int, default=60)
    sub.add_parser("verify")
    a = p.parse_args()
    if a.cmd == "verify":
        broken = store().verify()
        print("해시 사슬 정상" if broken is None else f"순번 {broken}부터 변조 의심")
        raise SystemExit(0 if broken is None else 1)
    exporter = exporter_from_env()
    print(f"감사 기록 내보내기: {type(exporter).__name__}, 주기 {a.interval}초")
    while True:
        counts = export_pending(store(), exporter)
        if counts["exported"] or counts["failed"]:
            print(f"이번 주기: {counts}")
        if a.once:
            raise SystemExit(1 if counts["failed"] else 0)
        time.sleep(a.interval)


if __name__ == "__main__":
    main()
