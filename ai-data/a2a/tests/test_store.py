"""C2: 영속 저장소(표준 sqlite3, 설정으로 PostgreSQL DSN). 재시작해도 유지되는지 본다."""

import tempfile
import unittest
from pathlib import Path

from cellsure_ax import store


class DbTest(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "var" / "ax.db"

    def test_경로를_주면_sqlite_파일을_만들고_다시_열어도_남는다(self):
        store.Db(str(self.path)).state_set("k", {"a": 1})
        self.assertEqual(store.Db(str(self.path)).state_get("k"), {"a": 1})   # 재시작

    def test_없는_키는_None이고_덮어쓸_수_있다(self):
        db = store.Db(str(self.path))
        self.assertIsNone(db.state_get("없음"))
        db.state_set("k", {"v": 1})
        db.state_set("k", {"v": 2})
        self.assertEqual(db.state_get("k"), {"v": 2})

    def test_postgres_DSN은_드라이버가_없으면_분명한_오류로_멈춘다(self):
        with self.assertRaises(SystemExit) as e:
            store.Db("postgresql://u@h/db", connector=lambda dsn: (_ for _ in ()).throw(ImportError("psycopg")))
        self.assertIn("psycopg", str(e.exception))

    def test_postgres는_자리표시자를_바꿔_같은_SQL을_쓴다(self):
        self.assertEqual(store.to_pg("SELECT * FROM t WHERE a=? AND b=?"), "SELECT * FROM t WHERE a=%s AND b=%s")

    def test_기본_저장소는_AX_DB로_고른다(self):
        db = store.open_default({"AX_DB": str(self.path)})
        db.state_set("x", {"y": 1})
        self.assertTrue(self.path.exists())


class TaskStoreTest(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = store.Db(str(Path(tmp.name) / "ax.db"))

    def task(self, tid="t1", state="working"):
        return {"kind": "task", "id": tid, "status": {"state": state}, "artifacts": [], "history": []}

    def test_Task를_저장하고_다른_인스턴스에서도_읽는다(self):
        store.TaskStore(self.db, "agent-a").put(self.task())
        self.assertEqual(store.TaskStore(self.db, "agent-a").get("t1")["id"], "t1")

    def test_다른_Agent의_Task는_보이지_않는다(self):
        store.TaskStore(self.db, "agent-a").put(self.task())
        self.assertIsNone(store.TaskStore(self.db, "agent-b").get("t1"))

    def test_재시작하면_끝나지_않은_Task는_중단됨으로_표시한다(self):
        ts = store.TaskStore(self.db, "agent-a")
        ts.put(self.task("t1", "working"))
        ts.put(self.task("t2", "completed"))
        self.assertEqual(ts.interrupt_unfinished("재시작으로 중단"), 1)
        self.assertEqual(ts.get("t1")["status"]["state"], "failed")
        self.assertIn("재시작으로 중단", ts.get("t1")["status"]["message"]["parts"][0]["text"])
        self.assertEqual(ts.get("t2")["status"]["state"], "completed")


class DedupTest(unittest.TestCase):

    def test_창_안에서는_중복이고_지나면_다시_보낼_수_있다(self):
        with tempfile.TemporaryDirectory() as tmp:
            now = [1000.0]
            d = store.Dedup(store.Db(str(Path(tmp) / "ax.db")), window=600, clock=lambda: now[0])
            self.assertFalse(d.seen("k"))
            d.mark("k")
            self.assertTrue(d.seen("k"))
            now[0] += 601
            self.assertFalse(d.seen("k"))
            d.mark("k")
            self.assertEqual(d.purge(), 0)    # 방금 찍은 것은 안 지운다
            now[0] += 601
            self.assertEqual(d.purge(), 1)    # 오래된 것은 정리한다(메모리 무한 증가 방지)

    def test_재시작해도_중복을_기억한다(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "ax.db")
            store.Dedup(store.Db(path), 600, clock=lambda: 10.0).mark("k")
            self.assertTrue(store.Dedup(store.Db(path), 600, clock=lambda: 20.0).seen("k"))


class DeadLetterTest(unittest.TestCase):

    def test_실패_횟수를_세고_한도를_넘으면_dead_letter로_남긴다(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = store.Db(str(Path(tmp) / "ax.db"))
            self.assertEqual(db.attempt("proposal:9", "BE 503"), 1)
            self.assertEqual(db.attempt("proposal:9", "BE 503"), 2)
            db.dead_letter("proposal_events", "proposal:9", "REASON_REJECTED", 3, "BE 503")
            rows = db.dead_letters("proposal_events")
            self.assertEqual([(r["ref"], r["attempts"], r["reason"]) for r in rows], [("proposal:9", 3, "BE 503")])
            db.clear_attempts("proposal:9")
            self.assertEqual(db.attempt("proposal:9", "x"), 1)


if __name__ == "__main__":
    unittest.main()
