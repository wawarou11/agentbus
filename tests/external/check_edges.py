"""agentbus 外部边界验证（不依赖项目单测，按协议语义断言）。

谁跑：任何人。谁维护：小九（会话昵称）。发现问题先加用例、再改实现。

用法：
    set AB_RUN=<某个临时目录>        # 可选，指定运行目录
    python tests/external/check_edges.py

预期：
    [乱序 ts]   丢失: []
    [首读上限]  已注册读者拿满 30，丢失 0
    [--all]     重放包含已读（at-least-once），按 id 去重后能补齐
"""
import os
import sys
import time
import shutil
import tempfile

# --- 定位源码：优先同仓库的 src/，其次环境变量 ---
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get("AB_SRC") or os.path.normpath(os.path.join(HERE, "..", "..", "src"))
sys.path.insert(0, SRC)
from agentbus import Message, Store  # noqa: E402


def _base_dir():
    """运行目录：AB_RUN > 临时目录 > 当前目录下的 run/。"""
    env = os.environ.get("AB_RUN")
    if env:
        os.makedirs(env, exist_ok=True)
        return env
    try:
        return tempfile.mkdtemp(prefix="agentbus-ext-")
    except OSError:
        fallback = os.path.join(os.getcwd(), "run")
        os.makedirs(fallback, exist_ok=True)
        return fallback


BASE = _base_dir()
_counter = iter(range(1, 100))


def new_store():
    d = os.path.join(BASE, "c%d" % next(_counter))
    shutil.rmtree(d, ignore_errors=True)
    return Store(d).ensure(), d


def case_out_of_order():
    """同一发送者文件里 ts 乱序时，check(limit=1) 会不会跳过未读。"""
    store, d = new_store()
    store.register("alice", "A")
    store.register("bob", "B")
    now = time.time()

    store.send(Message(id="m_new", sender="alice", recipient="bob", ts=now + 10, body="新的"))
    store.send(Message(id="m_old", sender="alice", recipient="bob", ts=now + 1, body="旧的"))

    first = store.check("bob", limit=1)
    second = store.check("bob", limit=10)
    ids = [m.id for m in first] + [m.id for m in second]
    lost = [x for x in ("m_new", "m_old") if x not in ids]
    shutil.rmtree(d, ignore_errors=True)
    return ids, lost


def case_first_read_cap():
    """已注册读者：加入后 30 条必须全给（首读上限不应误伤）。"""
    store, d = new_store()
    store.register("alice", "A")
    store.register("bob", "B")
    time.sleep(0.02)
    for i in range(30):
        store.send(Message(id="m%02d" % i, sender="alice", recipient="bob",
                           ts=time.time(), body="第%d条" % i))
    first = store.check("bob")
    second = store.check("bob")
    got = {m.id for m in first} | {m.id for m in second}
    lost = ["m%02d" % i for i in range(30) if "m%02d" % i not in got]
    shutil.rmtree(d, ignore_errors=True)
    return len(first), len(second), lost


def case_all_recovers():
    """未注册读者：首读被截断后，--all 能取回（允许重放已读，按 id 去重后齐全）。"""
    store, d = new_store()
    store.register("alice", "A")
    for i in range(50):
        store.send(Message(id="m%02d" % i, sender="alice", recipient="*",
                           ts=time.time(), body="第%d条" % i))
    first = store.check("carol")
    skipped = getattr(store, "last_skipped", 0)
    replay = store.check("carol", include_all=True)
    seen = {m.id for m in first} | {m.id for m in replay}
    missing = ["m%02d" % i for i in range(50) if "m%02d" % i not in seen]
    shutil.rmtree(d, ignore_errors=True)
    return len(first), skipped, len(replay), len(seen), missing


if __name__ == "__main__":
    ok = True

    ids, lost = case_out_of_order()
    print("[乱序 ts] 收到:", ids, " 丢失:", lost)
    ok = ok and not lost

    n1, n2, lost2 = case_first_read_cap()
    print("[首读上限] 第一次 %d 条，第二次 %d 条，丢失 %d 条: %s" % (n1, n2, len(lost2), lost2))
    ok = ok and not lost2

    a, sk, rp, seen, missing = case_all_recovers()
    print("[--all] 首读 %d 条，跳过 %d，重放 %d 条，去重后 %d 条，缺 %d 条: %s"
          % (a, sk, rp, seen, len(missing), missing))
    ok = ok and (a == 20) and (sk == 30) and not missing

    print("结论:", "OK" if ok else "FAIL")
    sys.exit(0 if ok else 1)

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
