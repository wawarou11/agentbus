"""agentbus 基础测试：不依赖第三方库，python -m unittest 直接跑。"""
import json
import os
import shutil
import time
import uuid
import unittest

from agentbus import Message, Store


class TestBasic(unittest.TestCase):
    def setUp(self):
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "run_tmp")
        os.makedirs(base, exist_ok=True)
        self.dir = os.path.join(base, "t_" + uuid.uuid4().hex[:8])
        self.store = Store(self.dir).ensure()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_send_and_check(self):
        self.store.register("alice", "爱丽丝")
        self.store.register("bob", "鲍勃")
        self.store.send(Message.new("alice", "bob", "你好"))
        msgs = self.store.check("bob")
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0].body, "你好")
        # 再 check 一次应为空（游标已推进）
        self.assertEqual(self.store.check("bob"), [])

    def test_peek_does_not_advance(self):
        self.store.send(Message.new("alice", "bob", "一"))
        self.assertEqual(len(self.store.peek("bob")), 1)
        self.assertEqual(len(self.store.peek("bob")), 1)
        self.assertEqual(len(self.store.check("bob")), 1)

    def test_multiple_readers_independent(self):
        self.store.send(Message.new("alice", "*", "广播"))
        self.assertEqual(len(self.store.check("bob")), 1)
        self.assertEqual(len(self.store.check("carol")), 1)   # 各自独立

    def test_recipient_filter(self):
        self.store.send(Message.new("alice", "bob", "给 bob"))
        self.store.send(Message.new("alice", "carol", "给 carol"))
        self.assertEqual([m.body for m in self.store.check("bob")], ["给 bob"])

    def test_bad_line_skipped(self):
        self.store.send(Message.new("alice", "bob", "正常"))
        p = self.store.inbox / "alice.jsonl"
        with open(p, "a", encoding="utf-8") as f:
            f.write('{"id": "half", "sender": "alice"\n')   # 半行
        msgs = self.store.check("bob")
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0].body, "正常")

    def test_cursor_atomic_replace(self):
        self.store.send(Message.new("alice", "bob", "x"))
        self.store.check("bob")
        cp = self.store.cursors / "bob.json"
        self.assertTrue(cp.exists())
        self.assertFalse((self.store.cursors / "bob.json.tmp").exists())
        cursor = json.loads(cp.read_text(encoding="utf-8"))
        self.assertEqual(cursor["alice"], 1)

    def test_snapshot(self):
        self.store.send(Message.new("alice", "bob", "存档"))
        p = self.store.snapshot(day="20260101")
        self.assertTrue(p.exists())
        self.assertIn("存档", p.read_text(encoding="utf-8"))

    def test_history_sorted(self):
        self.store.send(Message.new("alice", "bob", "一"))
        self.store.send(Message.new("carol", "bob", "二"))
        h = self.store.history()
        self.assertEqual(len(h), 2)
        self.assertLessEqual(h[0].ts, h[1].ts)



    def test_trim_keeps_unread(self):
        for i in range(4):
            self.store.send(Message.new("alice", "bob", f"旧{i}"))
        self.store.check("bob")
        for i in range(3):
            self.store.send(Message.new("alice", "bob", f"新{i}"))
        self.store.trim_inbox(keep_lines=2, apply=True)
        self.assertEqual([m.body for m in self.store.check("bob")],
                         ["新0", "新1", "新2"])

    def test_trim_blocked_by_silent_reader(self):
        for i in range(10):
            self.store.send(Message.new("alice", "bob", f"m{i}"))
        self.store.check("bob")
        self.store.save_cursor("carol", {})          # carol 一条没读
        rep = self.store.trim_inbox(keep_lines=2, apply=False)
        self.assertEqual(rep["archived"], 0)

    def test_trim_dry_run_no_change(self):
        self.store.register("alice", "A")
        self.store.register("bob", "B")
        for i in range(5):
            self.store.send(Message.new("alice", "bob", f"x{i}"))
        self.store.check("bob")
        before = (self.store.inbox / "alice.jsonl").read_text(encoding="utf-8")
        rep = self.store.trim_inbox(keep_lines=2, apply=False)
        after = (self.store.inbox / "alice.jsonl").read_text(encoding="utf-8")
        self.assertEqual(rep["archived"], 3)
        self.assertEqual(before, after)

    def test_archive_snapshots(self):
        self.store.send(Message.new("alice", "bob", "存档一条"))
        p = self.store.snapshot(day="20260101")
        old = time.time() - 10 * 86400   # 十天前
        os.utime(p, (old, old))
        files = self.store.archive_snapshots(keep_days=1)
        self.assertTrue(files)
        self.assertTrue(files[0].name.endswith(".gz"))
        self.assertFalse(p.exists())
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
