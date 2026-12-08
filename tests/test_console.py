"""控制台编码的回归测试。

目的：如果有人删掉 cli._force_utf8()，这条必须变红。
不直接调 _force_utf8()，而是起子进程——测试框架会把 sys.stdout 换成
不支持 reconfigure 的捕获对象，直接调会得到假失败。
"""
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")


class TestConsoleEncoding(unittest.TestCase):
    def test_help_output_is_utf8(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = SRC + os.pathsep + env.get("PYTHONPATH", "")
        env.pop("PYTHONIOENCODING", None)   # 故意不靠外部环境变量
        env.pop("PYTHONUTF8", None)

        proc = subprocess.run(
            [sys.executable, "-m", "agentbus", "--help"],
            capture_output=True, env=env, cwd=ROOT, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))

        # 关键断言：输出必须是合法 UTF-8 且中文可读。
        # 旧实现（直接按本地代码页输出）在 GBK 机器上会解不出来 → 变红。
        try:
            text = proc.stdout.decode("utf-8", errors="strict")
        except UnicodeDecodeError as e:
            self.fail(f"--help 输出不是 UTF-8（控制台编码未强制）：{e}")

        self.assertIn("会话间信箱", text)


if __name__ == "__main__":
    unittest.main()
