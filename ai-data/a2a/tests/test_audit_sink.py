"""F5: 감사 기록 추가 전용 저장과 외부 내보내기 훅. 실제 외부 연동은 없다(가짜 전송기·가짜 S3)."""

import io
import json
import logging
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cellsure_ax import audit_sink, gateway, intranet_auth, notify_mcp


class StoreCase(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.store = audit_sink.AuditStore(self.dir / "audit.db")


class AuditStoreTest(StoreCase):

    def test_기록은_순서대로_쌓이고_그대로_읽힌다(self):
        a = self.store.append("gateway", {"agent": "dept-agent", "status": 200})
        b = self.store.append("notify", {"to": "8", "outcome": "SENT"})

        rows = self.store.read_after(0, 10)
        self.assertEqual((a, b), (1, 2))
        self.assertEqual([(r["seq"], r["source"]) for r in rows], [(1, "gateway"), (2, "notify")])
        self.assertEqual(rows[0]["entry"], {"agent": "dept-agent", "status": 200})
        self.assertEqual([r["seq"] for r in self.store.read_after(1, 10)], [2])

    def test_저장소_안에서_고치거나_지울_수_없다(self):
        self.store.append("mcp", {"tool": "get_gaps"})
        conn = sqlite3.connect(self.dir / "audit.db")
        for sql in ("UPDATE audit_events SET source = 'x'", "DELETE FROM audit_events"):
            with self.assertRaises(sqlite3.DatabaseError, msg=sql) as e:
                conn.execute(sql)
            self.assertIn("append-only", str(e.exception))
        conn.close()

    def test_몰래_고치면_해시_사슬_검증이_깨진_위치를_알려_준다(self):
        for i in range(3):
            self.store.append("gateway", {"n": i})
        self.assertIsNone(self.store.verify())

        conn = sqlite3.connect(self.dir / "audit.db")
        conn.execute("DROP TRIGGER audit_events_no_update")   # 저장소 밖에서 DB를 직접 열어 고치는 공격
        conn.execute("UPDATE audit_events SET entry = '{\"n\": 99}' WHERE seq = 2")
        conn.commit()
        conn.close()

        self.assertEqual(self.store.verify(), 2)

    def test_내보낸_위치는_따로_남고_기록은_그대로다(self):
        self.store.append("gateway", {"n": 1})
        self.assertEqual(self.store.exported_upto(), 0)
        self.store.mark_exported(1)
        self.assertEqual(self.store.exported_upto(), 1)
        self.assertEqual(len(self.store.read_after(0, 10)), 1)


class ExportTest(StoreCase):

    def fill(self, n=5):
        for i in range(n):
            self.store.append("gateway", {"n": i})

    def test_파일로_내보내고_위치를_옮긴다(self):
        self.fill(3)
        out = self.dir / "export.jsonl"
        counts = audit_sink.export_pending(self.store, audit_sink.FileExporter(out), batch=2)

        lines = [json.loads(x) for x in out.read_text().splitlines()]
        self.assertEqual([x["seq"] for x in lines], [1, 2, 3])
        self.assertEqual((counts["exported"], counts["failed"]), (3, 0))
        self.assertEqual(self.store.exported_upto(), 3)
        again = audit_sink.export_pending(self.store, audit_sink.FileExporter(out))
        self.assertEqual(again["exported"], 0)   # 다시 내보내지 않는다

    def test_내보내기가_실패하면_위치를_옮기지_않고_다음에_같은_것부터_다시(self):
        self.fill(3)

        class Flaky:
            def __init__(self):
                self.calls = []

            def send(self, events):
                self.calls.append([e["seq"] for e in events])
                if len(self.calls) == 2:
                    raise audit_sink.ExportError("SIEM 503")

        exporter = Flaky()
        counts = audit_sink.export_pending(self.store, exporter, batch=2, log=lambda m: None)
        self.assertEqual((counts["exported"], counts["failed"]), (2, 1))
        self.assertEqual(self.store.exported_upto(), 2)

        exporter.send = lambda events: exporter.calls.append([e["seq"] for e in events])
        audit_sink.export_pending(self.store, exporter, batch=2)
        self.assertEqual(exporter.calls[-1], [3])

    def test_SIEM_웹훅은_묶음으로_보내고_실패_응답이면_오류(self):
        sent = []

        def post(url, body, headers):
            sent.append((url, json.loads(body), headers))
            return 202

        hook = audit_sink.WebhookExporter("https://siem.example/ingest", token="t0k", post=post)
        self.fill(2)
        hook.send(self.store.read_after(0, 10))
        url, body, headers = sent[0]
        self.assertEqual((url, [e["seq"] for e in body["events"]]), ("https://siem.example/ingest", [1, 2]))
        self.assertEqual(headers["Authorization"], "Bearer t0k")

        with self.assertRaises(audit_sink.ExportError):
            audit_sink.WebhookExporter("https://siem.example/ingest", post=lambda *a: 503).send([{"seq": 1}])

    def test_S3_Object_Lock으로_쓰기_금지_기간을_걸어_올린다(self):
        calls = []

        class FakeS3:
            def put_object(self, **kw):
                calls.append(kw)

        now = audit_sink.datetime(2026, 11, 27, tzinfo=audit_sink.timezone.utc)
        s3 = audit_sink.S3ObjectLockExporter("audit-bucket", prefix="cellsure/ax", retention_days=1825,
                                             client=FakeS3(), clock=lambda: now)
        self.fill(3)
        s3.send(self.store.read_after(0, 10))

        kw = calls[0]
        self.assertEqual(kw["Bucket"], "audit-bucket")
        self.assertEqual(kw["Key"], "cellsure/ax/000000000001-000000000003.jsonl")
        self.assertEqual(kw["ObjectLockMode"], "COMPLIANCE")
        self.assertEqual(kw["ObjectLockRetainUntilDate"], now + audit_sink.timedelta(days=1825))
        self.assertEqual(len(kw["Body"].decode().splitlines()), 3)

    def test_S3_클라이언트_오류도_내보내기_오류로_바꾼다(self):
        class Broken:
            def put_object(self, **kw):
                raise RuntimeError("AccessDenied")

        with self.assertRaises(audit_sink.ExportError):
            audit_sink.S3ObjectLockExporter("b", client=Broken()).send([{"seq": 1, "source": "x", "entry": {}}])


class ConfigTest(unittest.TestCase):

    def test_기본은_파일_내보내기(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertIsInstance(audit_sink.exporter_from_env(), audit_sink.FileExporter)

    def test_설정으로_고른다(self):
        env = {"AX_AUDIT_EXPORT": "siem", "AX_AUDIT_SIEM_URL": "https://siem.example/in", "AX_AUDIT_SIEM_TOKEN": "x"}
        with mock.patch.dict("os.environ", env, clear=True):
            self.assertIsInstance(audit_sink.exporter_from_env(), audit_sink.WebhookExporter)
        env = {"AX_AUDIT_EXPORT": "s3", "AX_AUDIT_S3_BUCKET": "b", "AX_AUDIT_S3_RETENTION_DAYS": "30"}
        with mock.patch.dict("os.environ", env, clear=True):
            s3 = audit_sink.exporter_from_env(s3_client=object())
            self.assertEqual((s3.bucket, s3.retention_days), ("b", 30))

    def test_필수_설정이_없거나_모르는_값이면_시작하지_않는다(self):
        for env in ({"AX_AUDIT_EXPORT": "siem"}, {"AX_AUDIT_EXPORT": "s3"}, {"AX_AUDIT_EXPORT": "kafka"}):
            with mock.patch.dict("os.environ", env, clear=True), self.assertRaises(SystemExit, msg=env):
                audit_sink.exporter_from_env(s3_client=object())


class RecordTest(StoreCase):

    def test_기록하면_저장소에_쌓인다(self):
        with mock.patch.object(audit_sink, "_store", self.store):
            audit_sink.record("notify", {"to": "8", "outcome": "SENT"})
        self.assertEqual(self.store.read_after(0, 5)[0]["entry"]["outcome"], "SENT")

    def test_저장이_실패해도_업무를_막지_않고_오류를_로그에_남긴다(self):
        class Broken:
            def append(self, *a):
                raise sqlite3.OperationalError("disk full")

        with mock.patch.object(audit_sink, "_store", Broken()), self.assertLogs(audit_sink.log, logging.ERROR) as logs:
            audit_sink.record("gateway", {"status": 200})   # 예외 없이 돌아온다
        self.assertIn("disk full", logs.output[0])

    def test_게이트웨이_MCP_알림_세_곳이_같은_저장소에_출처를_달아_쌓는다(self):
        with mock.patch.object(audit_sink, "_store", self.store), tempfile.TemporaryDirectory() as d:
            logfile = Path(d) / "gw.jsonl"
            with mock.patch.object(gateway, "LOG_PATH", logfile):
                gw = gateway.Gateway({}, "SYNTHETIC", None)
                gw._log({"agent": "dept-agent"}, "SYNTHETIC", None, 200, gw.clock(), {})
            intranet_auth.audit("8", "client:x", "get_gaps", "ok", 0.1, path=Path(d) / "mcp.jsonl")
            with mock.patch.object(notify_mcp, "AUDIT_PATH", Path(d) / "n.jsonl"):
                notify_mcp._audit("dept-agent", "8", "AGGREGATE_HOLD", "teams", "SENT")

        self.assertEqual([r["source"] for r in self.store.read_after(0, 10)], ["gateway", "mcp", "notify"])
        self.assertIsNone(self.store.verify())


if __name__ == "__main__":
    unittest.main()
