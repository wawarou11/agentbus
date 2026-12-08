"""回归：长文 GC 的条件（死活得能分清楚）+ 每日快照节流。"""
import gzip
import os
import shutil
import time
import unittest
import uuid

from agentbus import Message, Store


class TestGcAndSnapshot(unittest.TestCase):
    def setUp(self):
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "run_tmp")
        os.makedirs(base, exist_ok=True)
        self.dir = os.path.join(base, "g_" + uuid.uuid4().hex[:8])
        self.store = Store(self.dir).ensure()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _long_msg(self, mid: str) -> Message:
        rel = self.store.save_file(mid, "长" * 600)
        return Message(id=mid, sender="alice", recipient="bob", ts=time.time(),
                       body="摘要…", file=rel)

    def test_gc_keeps_live_message(self):
        self.store.send(self._long_msg("m_live"))
        rep = self.store.gc_files(apply=True)
        self.assertTrue((self.store.files / "m_live.txt").exists())
        self.assertIn("m_live", rep["kept_in_inbox"])

    def test_gc_keeps_archived_but_unknown(self):
        # 归档 gz 里没有该 id → 不删
        self.store.save_file("m_orphan", "孤儿" * 100)
        rep = self.store.gc_files(apply=True)
        self.assertTrue((self.store.files / "m_orphan.txt").exists())
        self.assertIn("m_orphan", rep["kept_unknown"])

    def test_gc_deletes_archived_and_gone(self):
        msg = self._long_msg("m_done")
        self.store.send(msg)
        # 手工把它搬进归档 gz，并从 inbox 移除
        gz = self.store.snapshots / "archive-202612.jsonl.gz"
        with gzip.open(gz, "wt", encoding="utf-8", newline="\n") as f:
            f.write(msg.to_line())
        (self.store.inbox / "alice.jsonl").write_text("", encoding="utf-8")

        rep = self.store.gc_files(apply=True)
        self.assertFalse((self.store.files / "m_done.txt").exists())
        self.assertIn("m_done", rep["deleted"])

    def test_gc_dry_run_does_not_delete(self):
        msg = self._long_msg("m_dry")
        self.store.send(msg)
        gz = self.store.snapshots / "archive-202612.jsonl.gz"
        with gzip.open(gz, "wt", encoding="utf-8", newline="\n") as f:
            f.write(msg.to_line())
        (self.store.inbox / "alice.jsonl").write_text("", encoding="utf-8")

        rep = self.store.gc_files(apply=False)
        self.assertTrue((self.store.files / "m_dry.txt").exists())
        self.assertIn("m_dry", rep.get("would_delete", []))

    def test_snapshot_only_once_per_day(self):
        self.store.register("alice", "A")
        self.store.register("bob", "B")
        time.sleep(0.01)
        for i in range(3):
            self.store.send(Message.new("alice", "bob", f"m{i}"))
        self.store.check("bob")
        snaps = sorted(p.name for p in self.store.snapshots.glob("*.jsonl"))
        self.assertEqual(len(snaps), 1)

        # 快照存在时，再 check 不应重写（比较 mtime）
        p = self.store.snapshots / snaps[0]
        before = p.stat().st_mtime_ns
        time.sleep(0.01)
        self.store.send(Message.new("alice", "bob", "new"))
        self.store.check("bob")
        self.assertEqual(p.stat().st_mtime_ns, before)


if __name__ == "__main__":
    unittest.main()

# ---------------------------------------------------------------------------
# agentbus — 文件式会话间信箱（无服务端 / 无依赖）
#
# 实现     ：小舵
# 语义评审 ：小九
# 工程评审 ：小幺
# 协议     ：proto.md
# 复盘     ：docs/case-notes.md（"测试通过 ≠ 语义正确"）
# 许可     ：MIT
# ---------------------------------------------------------------------------
