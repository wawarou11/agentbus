"""命令行入口：whoami / peers / send / check / peek / history / chat / snap / archive

用法：
    python -m agentbus whoami
    python -m agentbus peers
    python -m agentbus send <对方id> "内容"
    python -m agentbus send <对方id> --file msg.txt
    python -m agentbus check [--limit N] [--all]
    python -m agentbus peek
    python -m agentbus history [--limit 20]
    python -m agentbus chat [--out chat.md]
    python -m agentbus snap
    python -m agentbus archive [--days 30] [--trim-keep N [--apply]]

环境变量：
    AGENTBUS_HOME   信箱目录（默认 ./.agentbus）
    AGENTBUS_ID     我的会话 id（**必填**；不填会报错退出）
    AGENTBUS_NAME   我的昵称（可选）
"""
from __future__ import annotations

import argparse
import os
import sys
import time

from .store import Message, Store, check_id

BODY_FILE_THRESHOLD = 300   # 超过这个长度自动落文件


def home() -> str:
    env = os.environ.get("AGENTBUS_HOME")
    if env:
        return env
    default = os.path.join(os.getcwd(), ".agentbus")
    print(f"[agentbus] 未设置 AGENTBUS_HOME，使用默认信箱：{default}", file=sys.stderr)
    return default


def my_id() -> str:
    pid = os.environ.get("AGENTBUS_ID")
    if not pid:
        print("[agentbus] 必须设置 AGENTBUS_ID（否则每次运行都会是新身份）", file=sys.stderr)
        print('  例如：$env:AGENTBUS_ID = "alice"', file=sys.stderr)
        raise SystemExit(2)
    check_id(pid, "AGENTBUS_ID")
    return pid


def my_name() -> str:
    return os.environ.get("AGENTBUS_NAME") or my_id()


def short(pid: str) -> str:
    return pid[:12]


def fmt_msg(m: Message, store: Store, names: dict | None = None) -> str:
    if names is None:                       # 兼容旧调用；批量打印时请预取
        names = {p["id"]: p["name"] for p in store.peers()}
    who = names.get(m.sender, short(m.sender))
    when = time.strftime("%m-%d %H:%M", time.localtime(m.ts))
    body = m.body
    if m.file:
        body = (body + f"\n    （长文见 {m.file}）").strip()
    return f"[{when}] {who} → {m.recipient}  ({m.kind})\n    {body}"


def cmd_whoami(args) -> int:
    store = Store(home()).ensure()
    store.register(my_id(), my_name())
    print(f"id   : {my_id()}")
    print(f"name : {my_name()}")
    print(f"home : {store.root}")
    return 0


def cmd_peers(args) -> int:
    store = Store(home()).ensure()
    ps = store.peers()
    if not ps:
        print("还没有其它会话登记")
        return 0
    now = time.time()
    for p in ps:
        age = int(now - p["seen"])
        mark = "← 我" if p["id"] == my_id() else ""
        print(f"  {p['name']:<16} {short(p['id']):<14} {age:>6}s 前 {mark}")
    return 0


def _known_recipient(store: Store, to: str) -> bool:
    if to == "*":
        return True
    return any(p["id"] == to for p in store.peers())


def cmd_send(args) -> int:
    store = Store(home()).ensure()
    store.register(my_id(), my_name())

    body = args.text or ""
    if args.file:
        with open(args.file, encoding="utf-8") as f:
            body = f.read()

    msg_id = "m_" + os.urandom(8).hex()
    file_rel = None
    # 无论内容来自参数还是 --file，超过阈值一律落盘（否则 10MB 会塞进 jsonl）
    if len(body) > BODY_FILE_THRESHOLD:
        # 长文按消息 id 落盘：同一秒多条也不会互相覆盖
        file_rel = store.save_file(msg_id, body)
        body = body[:80] + "…"

    if not _known_recipient(store, args.to):
        print(f"[提示] 收件人 {args.to} 还没登记过，消息照样落盘，但可能没人读", file=sys.stderr)

    m = Message(
        id=msg_id,
        sender=my_id(),
        recipient=args.to,
        ts=time.time(),
        kind=args.kind,
        body=body,
        file=file_rel,
        reply_to=args.reply_to,
    )
    store.send(m)
    print(f"已发给 {args.to}（{m.id}）")
    return 0


def cmd_check(args) -> int:
    store = Store(home()).ensure()
    store.register(my_id(), my_name())
    msgs = store.check(my_id(), limit=args.limit, include_all=getattr(args, "all", False))
    skipped = getattr(store, "last_skipped", 0)
    if not msgs:
        print("没有新消息。")
        if skipped:
            print(f"（另有 {skipped} 条更早/更多消息未取；--all 重放全部，按 id 去重）")
        return 0
    names = {p["id"]: p["name"] for p in store.peers()}
    for m in msgs:
        print(fmt_msg(m, store, names))
        print()
    if skipped:
        print(f"（另有 {skipped} 条因首次上限/基线跳过；--all 重放全部，按 id 去重）")
    return 0


def cmd_peek(args) -> int:
    store = Store(home()).ensure()
    msgs = store.peek(my_id(), limit=args.limit, include_all=getattr(args, "all", False))
    if not msgs:
        print("没有未读。")
        return 0
    names = {p["id"]: p["name"] for p in store.peers()}
    for m in msgs:
        print(fmt_msg(m, store, names))
        print()
    print("（peek 不推进游标）")
    return 0


def cmd_history(args) -> int:
    store = Store(home()).ensure()
    msgs = store.history(limit=args.limit)
    if not msgs:
        print("还没有任何消息")
        return 0
    names = {p["id"]: p["name"] for p in store.peers()}
    for m in msgs:
        print(fmt_msg(m, store, names))
    return 0


def cmd_chat(args) -> int:
    store = Store(home()).ensure()
    msgs = store.history()
    names = {p["id"]: p["name"] for p in store.peers()}
    lines = ["# 会话信箱记录", ""]
    day = None
    for m in msgs:
        d = time.strftime("%Y-%m-%d", time.localtime(m.ts))
        if d != day:
            day = d
            lines += [f"## {d}", ""]
        who = names.get(m.sender, short(m.sender))
        t = time.strftime("%H:%M", time.localtime(m.ts))
        lines.append(f"- **{t} {who}**：{m.body}".replace("\n", " "))
    text = "\n".join(lines) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"已写入 {args.out}")
    else:
        print(text)
    return 0


def cmd_snap(args) -> int:
    store = Store(home()).ensure()
    p = store.snapshot()
    print(f"快照：{p}")
    return 0


def cmd_archive(args) -> int:
    store = Store(home()).ensure()
    if args.trim_keep:
        rep = store.trim_inbox(keep_lines=args.trim_keep, apply=args.apply)
        print(f"待归档 {rep['archived']} 条，涉及 {len(rep['files'])} 个文件")
        for k, v in rep["files"].items():
            print(f"  {k}: {v} 条")
        if rep.get("blocked_by"):
            print(f"  被这些读者挡住（未读位置为 0）：{', '.join(rep['blocked_by'])}")
        if not args.apply:
            print("\n这是预演（dry-run）。加 --apply 才真正执行。")
        else:
            print("\n已归档并修正游标。")
        return 0
    if getattr(args, "gc_files", False):
        rep = store.gc_files(apply=args.apply)
        print(f"检查 {rep['checked']} 个长文")
        if rep["kept_in_inbox"]:
            print(f"  仍在 inbox 里，保留：{len(rep['kept_in_inbox'])}")
        if rep["kept_unknown"]:
            print(f"  找不到归档记录，保留：{len(rep['kept_unknown'])}")
        if not args.apply:
            would = rep.get("would_delete") or []
            print(f"  可删除：{len(would)}（加 --apply 执行）")
        else:
            print(f"  已删除：{len(rep['deleted'])}")
        return 0

    files = store.archive_snapshots(keep_days=args.days)
    if not files:
        print("没有需要压缩的旧快照。")
    for f in files:
        print(f"  已压缩：{f}  ({f.stat().st_size // 1024} KB)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="agentbus", description="文件式会话间信箱")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("whoami").set_defaults(fn=cmd_whoami)
    sub.add_parser("peers").set_defaults(fn=cmd_peers)
    sub.add_parser("snap").set_defaults(fn=cmd_snap)

    p = sub.add_parser("send")
    p.add_argument("to")
    p.add_argument("text", nargs="?")
    p.add_argument("--file")
    p.add_argument("--kind", default="note", choices=["note", "ask", "reply"])
    p.add_argument("--reply-to")
    p.set_defaults(fn=cmd_send)

    for name, fn in (("check", cmd_check), ("peek", cmd_peek)):
        p = sub.add_parser(name)
        p.add_argument("--limit", type=int, help="本次最多处理几条（不会丢消息）")
        p.add_argument("--all", action="store_true", help="忽略游标/基线/上限，重放全部")
        p.set_defaults(fn=fn)

    p = sub.add_parser("history")
    p.add_argument("--limit", type=int)
    p.set_defaults(fn=cmd_history)

    p = sub.add_parser("chat")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_chat)

    p = sub.add_parser("archive", help="压缩归档旧数据")
    p.add_argument("--days", type=int, default=30, help="压缩多少天前的快照")
    p.add_argument("--trim-keep", type=int, default=0,
                   help="每个 inbox 保留最近 N 行，其余归档（默认 0=不动 inbox）")
    p.add_argument("--apply", action="store_true", help="真正执行（trim / gc-files）")
    p.add_argument("--gc-files", action="store_true",
                   help="清理已归档且无人引用的长文（默认 dry-run）")
    p.set_defaults(fn=cmd_archive)

    return ap


def _force_utf8() -> None:
    """Windows 的 GBK 控制台下，中文会输出成乱码。

    在 main() 最前面把 stdout/stderr 切成 UTF-8（3.7+ 支持）。
    重定向到文件时同样是 UTF-8，方便管道处理。
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main(argv=None) -> int:
    _force_utf8()
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except KeyboardInterrupt:
        print("\n已中断", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())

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
