"""C2: 영속 저장소. A2A 작업·확정 이벤트 커서·알림 중복 기록·dead-letter·비용 누적을 프로세스 밖에 둔다.

새 의존성 없이 표준 sqlite3로 한다. 다중 레플리카는 같은 PostgreSQL을 가리키면 된다.
  AX_DB=var/ax.db(기본, sqlite 파일 경로) | postgresql://user@host/db (psycopg가 설치된 이미지에서만. 아직 실제 DB로 시험하지 않았다)
SQL은 둘 다 되는 문법만 쓴다(`?` 자리표시자는 PostgreSQL에서 `%s`로 바꾼다, ON CONFLICT 업서트, 숫자는 DOUBLE PRECISION).
"""

import json
import os
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "var" / "ax.db"
MEMORY = ":memory:"
TERMINAL = {"completed", "failed", "rejected", "canceled"}

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS a2a_tasks (id TEXT PRIMARY KEY, ns TEXT NOT NULL, state TEXT NOT NULL, "
    "body TEXT NOT NULL, updated_at TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS ax_state (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS notify_dedup (key TEXT PRIMARY KEY, sent_at DOUBLE PRECISION NOT NULL)",
    "CREATE TABLE IF NOT EXISTS event_attempts (ref TEXT PRIMARY KEY, attempts INTEGER NOT NULL, "
    "last_reason TEXT NOT NULL, last_at TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS dead_letters (id TEXT PRIMARY KEY, source TEXT NOT NULL, ref TEXT NOT NULL, "
    "kind TEXT NOT NULL, attempts INTEGER NOT NULL, reason TEXT NOT NULL, at TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS llm_spend (id TEXT PRIMARY KEY, at TEXT NOT NULL, day TEXT NOT NULL, "
    "month TEXT NOT NULL, agent TEXT NOT NULL, usd DOUBLE PRECISION NOT NULL)",
)


def to_pg(sql):
    return sql.replace("?", "%s")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class _Shared:
    """메모리 DB는 연결이 닫히면 사라진다. 한 연결을 계속 쓰고 close()는 무시한다(시험·임시용)."""

    def __init__(self):
        self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        self.conn.row_factory = sqlite3.Row

    def __getattr__(self, name):
        return getattr(self.conn, name)

    def close(self):
        pass


def _sqlite_connect(path):
    if path == MEMORY:
        return _Shared()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def _pg_connect(dsn):
    import psycopg
    from psycopg.rows import dict_row
    return psycopg.connect(dsn, row_factory=dict_row)


class Db:
    """연결은 호출마다 연다(여러 프로세스·스레드가 같은 저장소를 쓴다. 호출량이 적다)."""

    def __init__(self, target, connector=None):
        self.pg = target.startswith(("postgres://", "postgresql://"))
        try:
            connect = connector or (_pg_connect if self.pg else _sqlite_connect)
            shared = connect(target) if target == MEMORY else None   # 메모리 DB는 한 연결을 나눠 쓴다
            self._connect = (lambda: shared) if shared else (lambda: connect(target))
            for statement in SCHEMA:
                self.execute(statement)
        except ImportError as e:
            raise SystemExit(f"PostgreSQL을 쓰려면 psycopg가 필요합니다(이미지에 설치): {e}") from e

    def execute(self, sql, params=()):
        conn = self._connect()
        try:
            cur = conn.execute(to_pg(sql) if self.pg else sql, params)
            rows = [dict(r) for r in cur.fetchall()] if cur.description else []
            conn.commit()
            return rows
        finally:
            conn.close()

    def ping(self):
        """준비 상태 확인(/readyz). 읽기 한 번."""
        self.execute("SELECT 1")

    # ---- 키-값(확정 이벤트 커서 등) ----
    def state_get(self, key):
        rows = self.execute("SELECT value FROM ax_state WHERE key = ?", (key,))
        return json.loads(rows[0]["value"]) if rows else None

    def state_set(self, key, value):
        self.execute("INSERT INTO ax_state (key, value) VALUES (?, ?) "
                     "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, json.dumps(value)))

    # ---- 건별 실패 횟수와 dead-letter(C3) ----
    def attempt(self, ref, reason):
        """실패를 한 번 기록하고 누적 횟수를 돌려준다."""
        self.execute("INSERT INTO event_attempts (ref, attempts, last_reason, last_at) VALUES (?, 1, ?, ?) "
                     "ON CONFLICT (ref) DO UPDATE SET attempts = event_attempts.attempts + 1, "
                     "last_reason = excluded.last_reason, last_at = excluded.last_at", (ref, reason, _now()))
        return self.execute("SELECT attempts FROM event_attempts WHERE ref = ?", (ref,))[0]["attempts"]

    def clear_attempts(self, ref):
        self.execute("DELETE FROM event_attempts WHERE ref = ?", (ref,))

    def dead_letter(self, source, ref, kind, attempts, reason):
        self.execute("INSERT INTO dead_letters (id, source, ref, kind, attempts, reason, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (uuid.uuid4().hex, source, ref, kind, attempts, reason, _now()))

    def dead_letters(self, source):
        return self.execute("SELECT ref, kind, attempts, reason, at FROM dead_letters WHERE source = ? ORDER BY at", (source,))


class TaskStore:
    """A2A Task 저장소. ns는 Agent 주소(부서 Agent마다 따로)."""

    def __init__(self, db, ns):
        self.db, self.ns = db, ns

    def ping(self):
        self.db.ping()

    def put(self, task):
        self.db.execute("INSERT INTO a2a_tasks (id, ns, state, body, updated_at) VALUES (?, ?, ?, ?, ?) "
                        "ON CONFLICT (id) DO UPDATE SET state = excluded.state, body = excluded.body, "
                        "updated_at = excluded.updated_at",
                        (task["id"], self.ns, task["status"]["state"], json.dumps(task, ensure_ascii=False), _now()))

    def get(self, task_id):
        rows = self.db.execute("SELECT body FROM a2a_tasks WHERE id = ? AND ns = ?", (task_id, self.ns))
        return json.loads(rows[0]["body"]) if rows else None

    def interrupt_unfinished(self, text):
        """이전 프로세스가 끝내지 못한 Task를 failed로 닫는다. 상대가 영원히 working으로 보지 않게."""
        marks = ",".join("?" * len(TERMINAL))
        rows = self.db.execute(f"SELECT body FROM a2a_tasks WHERE ns = ? AND state NOT IN ({marks})",
                               (self.ns, *sorted(TERMINAL)))
        for row in rows:
            task = json.loads(row["body"])
            task["status"] = {"state": "failed", "timestamp": _now(),
                              "message": {"kind": "message", "role": "agent", "messageId": uuid.uuid4().hex,
                                          "parts": [{"kind": "text", "text": text}]}}
            self.put(task)
        return len(rows)


class Dedup:
    """같은 알림을 window초 안에 다시 보내지 않기 위한 기록. 재시작해도 남는다."""

    def __init__(self, db, window, clock=time.time):
        self.db, self.window, self.clock = db, window, clock

    def seen(self, key):
        rows = self.db.execute("SELECT sent_at FROM notify_dedup WHERE key = ?", (key,))
        return bool(rows) and self.clock() - rows[0]["sent_at"] < self.window

    def mark(self, key):
        self.db.execute("INSERT INTO notify_dedup (key, sent_at) VALUES (?, ?) "
                        "ON CONFLICT (key) DO UPDATE SET sent_at = excluded.sent_at", (key, self.clock()))

    def purge(self):
        """창이 지난 기록을 지운다. 지운 개수."""
        old = self.db.execute("SELECT key FROM notify_dedup WHERE sent_at <= ?", (self.clock() - self.window,))
        self.db.execute("DELETE FROM notify_dedup WHERE sent_at <= ?", (self.clock() - self.window,))
        return len(old)


_default = {}


def open_default(env=os.environ):
    """AX_DB(기본 var/ax.db)를 연다. 같은 설정이면 한 번만 만든다."""
    target = env.get("AX_DB") or str(DEFAULT_PATH)
    if target not in _default:
        _default[target] = Db(target)
    return _default[target]
