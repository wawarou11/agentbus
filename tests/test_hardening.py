"""回归测试：小幺 review 的三条丢数据问题 + 若干静默出错。"""
import io
import os
import shutil
import time
import unittest
import uuid

from agentbus import Message, Store
from agentbus.store import check_id


class TestHardening(unittest.TestCase):
    def setUp(self):
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "run_tmp")
        os.makedirs(base, exist_ok=True)
        self.dir = os.path.join(base, "h_" + uuid.uuid4().hex[:8])
        self.store = Store(self.dir).ensure()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    # ---- P1-a：id 校验，防路径穿越 ----

    def test_reject_path_traversal(self):
        for bad in ("../../evil", "a/b", "..", ".", "", "x" * 65):
            with self.assertRaises(ValueError, msg=f"应拒绝 {bad!r}"):
                check_id(bad)

    def test_send_rejects_bad_sender(self):
        with self.assertRaises(ValueError):
            self.store.send(Message(id="m1", sender="../../evil",
                                    recipient="bob", ts=time.time(), body="x"))
        # 确认没有在信箱外写出文件
        outside = os.path.join(os.path.dirname(self.dir), "evil.jsonl")
        self.assertFalse(os.path.exists(outside))

    def test_send_rejects_bad_recipient(self):
        with self.assertRaises(ValueError):
            self.store.send(Message(id="m1", sender="alice",
                                    recipient="../x", ts=time.time(), body="x"))

    def test_broadcast_allowed(self):
        self.store.send(Message.new("alice", "*", "广播"))
        self.assertEqual(len(self.store.history()), 1)

    # ---- P1-b：长文按消息 id 落盘，同一秒不覆盖 ----

    def test_long_text_no_collision(self):
        now = time.time()
        for i in range(2):
            mid = f"m_len{i}"
            path = self.store.save_file(mid, f"正文{i}" * 200)
            self.assertTrue(path.startswith("files/"))
            saved = (self.store.root / path).read_text(encoding="utf-8")
            self.assertIn(f"正文{i}", saved)
        files = sorted(p.name for p in self.store.files.iterdir())
        self.assertEqual(len(files), 2)

    # ---- P1-c：trim TOCTOU —— 计划之后到达的消息不能被覆盖 ----

    def test_trim_toctou_does_not_lose_late_message(self):
        self.store.register("alice", "A")
        self.store.register("bob", "B")
        for i in range(300):
            self.store.send(Message.new("alice", "*", f"x{i:03d}"))
        self.store.check("bob", include_all=True)          # bob 全读

        def late_send(st):
            # 模拟：另一个进程在 trim 拿到锁之前，已经往 inbox 追加了一条
            # （直接写文件，不经过锁，等价于"先拿到锁的发送者"）
            late = Message.new("alice", "bob", "LATE-MESSAGE")
            with open(st.inbox / "alice.jsonl", "a", encoding="utf-8", newline="\n") as f:
                f.write(late.to_line())

        rep = self.store.trim_inbox(keep_lines=50, apply=True, _hook=late_send)
        self.assertGreater(rep["archived"], 0)

        bodies = [m.body for m in self.store.check("bob", include_all=True)]
        self.assertIn("LATE-MESSAGE", bodies)              # 晚到的消息必须还在

    # ---- P2：trim 报告能说出被谁挡住 ----

    def test_trim_reports_blocker(self):
        self.store.register("alice", "A")
        self.store.register("bob", "B")
        self.store.register("zombie", "Z")                 # 注册但永不读
        for i in range(100):
            self.store.send(Message.new("alice", "*", f"y{i:03d}"))
        self.store.check("bob", include_all=True)
        rep = self.store.trim_inbox(keep_lines=10, apply=False)
        self.assertEqual(rep["archived"], 0)
        self.assertIn("zombie", rep["blocked_by"])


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
