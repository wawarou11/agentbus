"""回归测试：小九 review 提出的 P1/P2 问题。"""
import json
import os
import shutil
import time
import unittest
import uuid

from agentbus import Message, Store


class TestReview(unittest.TestCase):
    def setUp(self):
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "run_tmp")
        os.makedirs(base, exist_ok=True)
        self.dir = os.path.join(base, "t_" + uuid.uuid4().hex[:8])
        self.store = Store(self.dir).ensure()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    # ---- P1：check --limit 不能丢消息 ----

    def test_check_limit_does_not_lose_messages(self):
        for i in range(20):
            self.store.send(Message.new("alice", "bob", f"m{i:02d}"))
        first = self.store.check("bob", limit=5)
        self.assertEqual(len(first), 5)
        rest = self.store.check("bob", limit=100)
        self.assertEqual(len(rest), 15)
        self.assertEqual(
            [m.body for m in first + rest],
            [f"m{i:02d}" for i in range(20)],
        )

    def test_check_limit_multiple_rounds(self):
        for i in range(10):
            self.store.send(Message.new("alice", "bob", f"x{i:02d}"))
        got = []
        for _ in range(5):
            got += [m.body for m in self.store.check("bob", limit=2)]
        self.assertEqual(got, [f"x{i:02d}" for i in range(10)])
        self.assertEqual(self.store.check("bob"), [])

    # ---- P2-1：新读者不被历史淹没 ----

    def test_new_reader_not_flooded(self):
        for i in range(50):
            self.store.send(Message.new("alice", "bob", f"旧{i}"))
        time.sleep(0.02)
        self.store.register("carol", "新来的")     # 加入时间晚于这些消息
        msgs = self.store.check("carol")
        self.assertEqual(msgs, [])

    def test_new_reader_can_see_all(self):
        for i in range(50):
            self.store.send(Message.new("alice", "*", f"旧{i}"))   # 广播
        time.sleep(0.02)
        self.store.register("carol")
        msgs = self.store.check("carol", include_all=True)
        self.assertEqual(len(msgs), 50)

    def test_first_read_capped(self):
        for i in range(50):
            self.store.send(Message.new("alice", "bob", f"m{i}"))
        msgs = self.store.check("bob")
        self.assertLessEqual(len(msgs), 20)      # 首次最多 20
        self.assertEqual(self.store.check("bob"), [])
        # 之后的新消息照常收
        self.store.send(Message.new("alice", "bob", "新的"))
        self.assertEqual([m.body for m in self.store.check("bob")], ["新的"])

    # ---- P2-2：并发注册不丢人 ----

    def test_register_inside_lock(self):
        self.store.register("alice", "A")
        self.store.register("bob", "B")
        ids = {p["id"] for p in self.store.peers()}
        self.assertEqual(ids, {"alice", "bob"})
        # 重复注册不覆盖 joined
        joined = self.store.joined_at("alice")
        time.sleep(0.01)
        self.store.register("alice", "A2")
        self.assertAlmostEqual(self.store.joined_at("alice"), joined, places=3)

    # ---- P2-4：归档幂等 ----

    def test_archive_idempotent(self):
        self.store.send(Message.new("alice", "bob", "一条"))
        p = self.store.snapshot(day="20260101")
        old = time.time() - 10 * 86400
        os.utime(p, (old, old))

        self.store.archive_snapshots(keep_days=1)
        gz = self.store.snapshots / "archive-202601.jsonl.gz"
        first = gz.read_bytes()

        # 再跑一次：没有新快照可压，内容必须不变
        self.store.archive_snapshots(keep_days=1)
        self.assertEqual(gz.read_bytes(), first)



    # ---- P1b：ts 乱序不能跳过未读 ----

    def test_out_of_order_ts_no_loss(self):
        import time as _t
        now = _t.time()
        self.store.register("alice", "A")
        self.store.register("bob", "B")
        self.store.send(Message(id="m_new", sender="alice", recipient="bob",
                                ts=now + 10, body="新的"))
        self.store.send(Message(id="m_old", sender="alice", recipient="bob",
                                ts=now + 1, body="旧的"))
        first = self.store.check("bob", limit=1)
        second = self.store.check("bob", limit=10)
        ids = {m.id for m in first + second}
        self.assertIn("m_new", ids)
        self.assertIn("m_old", ids)

    # ---- 首次上限必须可见 ----

    def test_first_cap_reports_skipped(self):
        # 未注册读者才会触发首读上限
        for i in range(30):
            self.store.send(Message.new("alice", "*", f"m{i:02d}"))
        msgs = self.store.check("stranger")
        self.assertEqual(len(msgs), 20)
        self.assertGreater(self.store.last_skipped, 0)   # 告诉调用者跳了 10 条

    # ---- P3：已注册读者的首次上限误伤 ----

    def test_registered_reader_gets_all_after_empty_check(self):
        import time as _t
        self.store.register("alice", "A")
        self.store.register("bob", "B")
        self.assertEqual(self.store.check("bob"), [])      # 先空 check 一次
        _t.sleep(0.02)
        for i in range(50):
            self.store.send(Message.new("alice", "bob", f"n{i:02d}"))
        msgs = self.store.check("bob")
        self.assertEqual(len(msgs), 50)                    # 必须全给

    def test_cursor_deleted_does_not_lose(self):
        import time as _t
        self.store.register("alice", "A")
        self.store.register("bob", "B")
        _t.sleep(0.02)
        for i in range(50):
            self.store.send(Message.new("alice", "bob", f"d{i:02d}"))
        (self.store.cursors / "bob.json").unlink(missing_ok=True)
        msgs = self.store.check("bob")
        self.assertEqual(len(msgs), 50)                    # 删游标也不许少给

    def test_unregistered_reader_still_capped(self):
        for i in range(50):
            self.store.send(Message.new("alice", "*", f"u{i:02d}"))
        msgs = self.store.check("stranger")                # 从没注册
        self.assertEqual(len(msgs), 20)
        self.assertGreater(self.store.last_skipped, 0)

    # ---- --all 必须能取回被跳过的消息 ----

    def test_all_can_recover_skipped(self):
        for i in range(50):
            self.store.send(Message.new("alice", "*", f"h{i:02d}"))
        first = self.store.check("carol")            # 未注册 → 20 条
        self.assertEqual(len(first), 20)
        self.assertGreater(self.store.last_skipped, 0)
        all_msgs = self.store.check("carol", include_all=True)
        self.assertEqual(len(all_msgs), 50)          # --all 取回全部
        self.assertEqual(len({m.id for m in all_msgs}), 50)

    # ---- 第 5 个：游标被删时 trim 不能剪掉别人没读的 ----

    def test_trim_respects_reader_without_cursor(self):
        self.store.register("alice", "A")
        self.store.register("bob", "B")
        self.store.register("carol", "C")
        for i in range(300):
            self.store.send(Message.new("alice", "*", f"x{i:03d}"))
        self.store.check("carol", include_all=True)      # carol 全读完
        self.store.check("bob", limit=5)                 # bob 只读 5 条
        (self.store.cursors / "bob.json").unlink(missing_ok=True)   # 模拟清理脚本

        rep = self.store.trim_inbox(keep_lines=50, apply=True)
        self.assertEqual(rep["archived"], 0)             # 一条都不能剪

        # bob 未读的消息必须还在
        got = self.store.check("bob", include_all=True, limit=5)
        self.assertEqual(len(got), 5)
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
