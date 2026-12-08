"""回归：CLI 的 --file 长文必须落盘；history 性能不随消息数线性爆炸。"""
import io
import os
import shutil
import time
import unittest
import uuid

from agentbus import Message, Store
from agentbus import cli


class TestCliFixes(unittest.TestCase):
    def setUp(self):
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "run_tmp")
        os.makedirs(base, exist_ok=True)
        self.home = os.path.join(base, "c_" + uuid.uuid4().hex[:8])
        os.environ["AGENTBUS_HOME"] = self.home
        os.environ["AGENTBUS_ID"] = "alice"
        os.environ["AGENTBUS_NAME"] = "A"

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)
        os.environ.pop("AGENTBUS_HOME", None)
        os.environ.pop("AGENTBUS_ID", None)
        os.environ.pop("AGENTBUS_NAME", None)

    def test_file_flag_spools_long_text(self):
        big = os.path.join(self.home + "_big.txt")
        os.makedirs(os.path.dirname(big), exist_ok=True)
        with io.open(big, "w", encoding="utf-8") as f:
            f.write("长" * 5000)

        cli.main(["send", "bob", "--file", big])
        store = Store(self.home)
        msgs = store.history()
        self.assertEqual(len(msgs), 1)
        m = msgs[0]
        self.assertIsNotNone(m.file, "--file 的长文也必须落盘")
        self.assertTrue((store.root / m.file).exists())
        self.assertLess(len(m.body), 200, "jsonl 里只应存摘要")

        # 短内容仍内联
        cli.main(["send", "bob", "短消息"])
        msgs = sorted(store.history(), key=lambda x: x.ts)
        self.assertIsNone(msgs[-1].file)

    def test_history_output_speed(self):
        store = Store(self.home).ensure()
        store.register("alice", "A")
        store.register("bob", "B")
        for i in range(300):
            store.send(Message.new("alice", "bob", f"m{i}"))
        buf = io.StringIO()
        old = __import__("sys").stdout
        __import__("sys").stdout = buf
        try:
            t0 = time.time()
            cli.main(["history", "--limit", "300"])
            dt = time.time() - t0
        finally:
            __import__("sys").stdout = old
        self.assertLess(dt, 2.0, f"300 条 history 用了 {dt:.2f}s")
        self.assertIn("m299", buf.getvalue())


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
