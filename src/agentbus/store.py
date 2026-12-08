"""agentbus: 基于文件的会话间信箱。

设计要点：
  · 消息只追加（append-only），history 永不改写
  · 每个发送者一个 .jsonl，写入互不抢锁
  · 每个读者一个游标文件，多读者互不干扰
  · 游标「连续前缀」推进：只跳过确定处理过的下标，绝不跨越未读
  · 读到半行/坏行直接跳过（崩溃容忍）
  · id 一律校验（防路径穿越）
  · trim 的「读行 → 算 cut → 写回 → 改游标」全在锁内（防 TOCTOU）
"""
from __future__ import annotations

import gzip
import json
import os
import re
import time
import uuid
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterator

FIRST_READ_CAP = 20      # 新读者首次最多收这么多条，避免被历史淹没

_VALID_ID = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")


def check_id(value: str, what: str = "id") -> str:
    """校验 id：只允许字母数字 _ . -，长度 1..64，且不能是 . / .."""
    if not isinstance(value, str) or not _VALID_ID.match(value) or value in (".", ".."):
        raise ValueError(f"非法 {what}: {value!r}（允许 [A-Za-z0-9_.-]，1-64 字符）")
    return value


@dataclass
class Message:
    id: str
    sender: str
    recipient: str
    ts: float
    kind: str = "note"           # note | ask | reply
    body: str = ""
    file: str | None = None      # 长文本落在文件里，body 只放摘要（相对 home）
    reply_to: str | None = None

    @staticmethod
    def new(sender: str, recipient: str, body: str, kind: str = "note",
            file: str | None = None, reply_to: str | None = None) -> "Message":
        return Message(
            id="m_" + uuid.uuid4().hex[:16],
            sender=check_id(sender, "sender"),
            recipient=recipient if recipient == "*" else check_id(recipient, "recipient"),
            ts=time.time(),
            kind=kind,
            body=body,
            file=file,
            reply_to=reply_to,
        )

    def to_line(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False) + "\n"

    @staticmethod
    def from_line(line: str) -> "Message | None":
        line = line.strip()
        if not line:
            return None
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            return None          # 半行/坏行：跳过
        try:
            return Message(
                id=d["id"], sender=d["sender"], recipient=d["recipient"],
                ts=float(d["ts"]), kind=d.get("kind", "note"),
                body=d.get("body", ""), file=d.get("file"),
                reply_to=d.get("reply_to"),
            )
        except (KeyError, TypeError, ValueError):
            return None


class Store:
    """一个信箱根目录。"""

    def __init__(self, root: str | os.PathLike):
        self.root = Path(root)
        self.inbox = self.root / "inbox"
        self.cursors = self.root / "cursors"
        self.snapshots = self.root / "snapshots"
        self.files = self.root / "files"
        self.lock_path = self.root / ".lock"
        self.peers_path = self.root / "peers.json"
        self.archive_index = self.snapshots / "archive-index.json"
        # 上一次 check 因首次上限/基线被跳过的消息数，供 CLI 提示
        self.last_skipped = 0

    # ---------- 初始化 ----------

    def ensure(self) -> "Store":
        for d in (self.inbox, self.cursors, self.snapshots, self.files):
            d.mkdir(parents=True, exist_ok=True)
        if not self.peers_path.exists():
            self._write_atomic(self.peers_path, {"peers": {}})
        return self

    # ---------- 原子写 ----------

    @staticmethod
    def _write_atomic(path: Path, obj: dict) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    @staticmethod
    def _write_atomic_text(path: Path, text: str) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    # ---------- 简易锁（跨进程）----------

    def _acquire(self, timeout: float = 5.0) -> None:
        deadline = time.time() + timeout
        while True:
            try:
                fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                return
            except FileExistsError:
                if time.time() > deadline:
                    try:
                        if time.time() - self.lock_path.stat().st_mtime > 60:
                            self.lock_path.unlink(missing_ok=True)
                            continue
                    except OSError:
                        pass
                    raise TimeoutError("agentbus: 拿不到锁")
                time.sleep(0.05)

    def _release(self) -> None:
        try:
            self.lock_path.unlink()
        except OSError:
            pass

    # ---------- 参与者 ----------

    def register(self, peer_id: str, name: str = "") -> None:
        """登记参与者。读-改-写全在锁内（并发注册不丢人）。"""
        check_id(peer_id, "peer_id")
        self.ensure()
        self._acquire()
        try:
            try:
                data = json.loads(self.peers_path.read_text(encoding="utf-8") or "{}")
            except json.JSONDecodeError:
                data = {"peers": {}}
            peers = data.setdefault("peers", {})
            entry = peers.setdefault(peer_id, {"name": name or peer_id,
                                              "seen": 0,
                                              "joined": time.time()})
            if name:
                entry["name"] = name
            entry["seen"] = time.time()
            entry.setdefault("joined", time.time())
            self._write_atomic(self.peers_path, data)
        finally:
            self._release()

    def peers(self) -> list[dict]:
        self.ensure()
        try:
            data = json.loads(self.peers_path.read_text(encoding="utf-8") or "{}")
        except json.JSONDecodeError:
            data = {}
        out = []
        for pid, v in (data.get("peers") or {}).items():
            out.append({"id": pid, "name": v.get("name", pid),
                        "seen": v.get("seen", 0), "joined": v.get("joined", 0)})
        return sorted(out, key=lambda p: -p["seen"])

    def joined_at(self, reader: str) -> float:
        for p in self.peers():
            if p["id"] == reader:
                return float(p.get("joined") or 0)
        return 0.0

    # ---------- 写入 ----------

    def send(self, msg: Message) -> Message:
        check_id(msg.sender, "sender")
        if msg.recipient != "*":
            check_id(msg.recipient, "recipient")
        self.ensure()
        path = self.inbox / f"{msg.sender}.jsonl"
        self._acquire()
        try:
            with open(path, "a", encoding="utf-8", newline="\n") as f:
                f.write(msg.to_line())
                f.flush()
                os.fsync(f.fileno())
        finally:
            self._release()
        return msg

    def save_file(self, msg_id: str, text: str) -> str:
        """把长文存到 files/<msg_id>.txt，返回相对 home 的路径。"""
        check_id(msg_id, "msg_id")
        self.ensure()
        name = f"{msg_id}.txt"
        self._write_atomic_text(self.files / name, text)
        return f"files/{name}"

    # ---------- 读取 ----------

    def _cursor_path(self, reader: str) -> Path:
        check_id(reader, "reader")
        return self.cursors / f"{reader}.json"

    def _load_cursor(self, reader: str) -> dict:
        p = self._cursor_path(reader)
        if not p.exists():
            return {}
        try:
            return json.loads(p.read_text(encoding="utf-8") or "{}")
        except json.JSONDecodeError:
            return {}

    def save_cursor(self, reader: str, cursor: dict) -> None:
        check_id(reader, "reader")
        self.ensure()
        self._acquire()
        try:
            self._write_atomic(self._cursor_path(reader), cursor)
        finally:
            self._release()

    def _read_file(self, sender: str) -> list[Message]:
        check_id(sender, "sender")
        path = self.inbox / f"{sender}.jsonl"
        if not path.exists():
            return []
        msgs: list[Message] = []
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = Message.from_line(line)
                if m is not None:
                    msgs.append(m)
        return msgs

    def _senders(self) -> Iterator[str]:
        for p in self.inbox.glob("*.jsonl"):
            yield p.stem

    def _plan(self, reader: str, include_all: bool) -> tuple[list, dict, int]:
        """算出待投递消息、可跳过下标、被丢弃的条数。

        返回 (pending, passable, dropped)
        """
        check_id(reader, "reader")
        cursor = self._load_cursor(reader)
        baseline = 0.0 if include_all else self.joined_at(reader)
        first_read = not self._cursor_path(reader).exists()
        pending: list[tuple[float, Message, str, int]] = []
        passable: dict[str, set[int]] = {}
        dropped = 0

        for sender in self._senders():
            if sender == reader:
                continue
            msgs = self._read_file(sender)
            # include_all（--all）语义：忽略游标、忽略基线、忽略首读上限
            start = 0 if include_all else int(cursor.get(sender, 0))
            for i in range(start, len(msgs)):
                m = msgs[i]
                mine = m.recipient in ("*", reader)
                fresh = include_all or not baseline or m.ts >= baseline
                if mine and fresh:
                    pending.append((m.ts, m, sender, i))
                else:
                    passable.setdefault(sender, set()).add(i)
                    if mine and not fresh:
                        dropped += 1

        pending.sort(key=lambda t: t[0])
        # 首次上限只对「没有基线」的读者生效：
        # 已注册读者的历史已被 joined 过滤，cap 只会误伤真正的新消息。
        cap_applies = first_read and not include_all and baseline == 0.0
        if cap_applies and len(pending) > FIRST_READ_CAP:
            dropped += len(pending) - FIRST_READ_CAP
            for _ts, _m, sender, idx in pending[:-FIRST_READ_CAP]:
                passable.setdefault(sender, set()).add(idx)
            pending = pending[-FIRST_READ_CAP:]

        return pending, passable, dropped

    def unread(self, reader: str, limit: int | None = None,
               include_all: bool = False) -> list[Message]:
        """只看不推进。"""
        self.ensure()
        pending, _passable, _dropped = self._plan(reader, include_all)
        picked = pending[:limit] if limit else pending
        self.last_skipped = max(0, len(pending) - len(picked))
        return [m for _ts, m, _s, _i in picked]

    def check(self, reader: str, limit: int | None = None,
              include_all: bool = False) -> list[Message]:
        """读未读并推进游标。

        · limit 只影响本次返回，不丢消息
        · 游标按「连续前缀」推进：遇到第一条没交出去的我的消息就停
          （因此 ts 与下标乱序也不会跳过任何消息）
        """
        self.ensure()
        pending, passable, dropped = self._plan(reader, include_all)
        picked = pending[:limit] if limit else pending
        self.last_skipped = max(0, len(pending) - len(picked)) + dropped
        if not picked:
            # 即使没有消息也落一次游标：让「首次读取」状态确定，
            # 避免游标文件一直缺失导致下次仍按首读处理。
            self.save_cursor(reader, self._load_cursor(reader))
            return []

        for _ts, _m, sender, idx in picked:
            passable.setdefault(sender, set()).add(idx)

        cursor = self._load_cursor(reader)
        for sender in set(list(passable.keys()) + [s for _t, _m, s, _i in picked]):
            cur = int(cursor.get(sender, 0))
            total = len(self._read_file(sender))
            marks = passable.get(sender, set())
            while cur < total and cur in marks:
                cur += 1
            cursor[sender] = cur
        self.save_cursor(reader, cursor)
        # 每天最多打一次快照（一次 stat 的成本，避免"完全手动 = 永远不跑"）
        today = self.snapshots / f"{time.strftime('%Y%m%d')}.jsonl"
        if not today.exists():
            try:
                self.snapshot()
            except OSError:
                pass
        return [m for _ts, m, _s, _i in picked]

    def peek(self, reader: str, limit: int | None = None,
             include_all: bool = False) -> list[Message]:
        return self.unread(reader, limit, include_all)

    def history(self, limit: int | None = None) -> list[Message]:
        self.ensure()
        out: list[Message] = []
        for sender in self._senders():
            out.extend(self._read_file(sender))
        out.sort(key=lambda m: m.ts)
        return out[-limit:] if limit else out

    # ---------- 快照 ----------

    def snapshot(self, day: str | None = None, keep_days: int = 14) -> Path:
        self.ensure()
        day = day or time.strftime("%Y%m%d")
        path = self.snapshots / f"{day}.jsonl"
        msgs = self.history()
        self._write_atomic_text(path, "".join(m.to_line() for m in msgs))
        olds = sorted(self.snapshots.glob("*.jsonl"))[:-keep_days]
        for p in olds:
            p.unlink(missing_ok=True)
        return path

    # ---------- 归档 ----------

    def _load_index(self) -> dict:
        try:
            return json.loads(self.archive_index.read_text(encoding="utf-8") or "{}")
        except (json.JSONDecodeError, OSError):
            return {}

    @staticmethod
    def _gz_ids(path: Path) -> set[str]:
        ids: set[str] = set()
        if not path.exists():
            return ids
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                for line in f:
                    m = Message.from_line(line)
                    if m:
                        ids.add(m.id)
        except OSError:
            pass
        return ids

    def archive_snapshots(self, keep_days: int = 30) -> list[Path]:
        """把旧快照压成按月合并的 gz。

        幂等：① 已归档日期记在 archive-index.json；② 写入前按消息 id 去重，
        因此即使崩在「replace 之后、写 index 之前」，重跑也不会重复。
        """
        self.ensure()
        index = self._load_index()
        done: set[str] = set(index.get("days") or [])
        cutoff = time.time() - keep_days * 86400
        by_month: dict[str, list[str]] = {}
        used_days: list[str] = []

        for p in sorted(self.snapshots.glob("*.jsonl")):
            if p.stem in done:
                continue
            if p.stat().st_mtime >= cutoff:
                continue
            month = p.stem[:6]
            by_month.setdefault(month, []).append(
                p.read_text(encoding="utf-8", errors="replace"))
            used_days.append(p.stem)

        produced: list[Path] = []
        for month, chunks in by_month.items():
            target = self.snapshots / f"archive-{month}.jsonl.gz"
            seen = self._gz_ids(target)
            new_lines: list[str] = []
            for chunk in chunks:
                for line in chunk.splitlines(True):
                    m = Message.from_line(line)
                    if m is None or m.id in seen:
                        continue
                    seen.add(m.id)
                    new_lines.append(m.to_line())
            if not new_lines:
                continue
            old = ""
            if target.exists():
                with gzip.open(target, "rt", encoding="utf-8") as f:
                    old = f.read()
            tmp = target.with_suffix(target.suffix + ".tmp")
            with gzip.open(tmp, "wt", encoding="utf-8", newline="\n") as f:
                f.write(old + "".join(new_lines))
            os.replace(tmp, target)
            produced.append(target)

        if used_days:
            index["days"] = sorted(done | set(used_days))
            self._write_atomic(self.archive_index, index)
            for day in used_days:
                (self.snapshots / f"{day}.jsonl").unlink(missing_ok=True)
        return produced

    def trim_inbox(self, keep_lines: int = 200, apply: bool = False,
                   _hook=None) -> dict:
        """把每个 inbox 的前若干行移到归档，保留最近 keep_lines 行。

        安全约束：
          · 截断位置不得超过任何读者的已读位置（否则丢未读）
          · 读者集合来自 peers.json（游标文件被删不代表读者不存在）
          · 读行 / 算 cut / 写回 / 改游标 **全在锁内**（防 TOCTOU：
            窗口期到达的新消息不会被旧内容覆盖）

        _hook: 仅供测试注入（模拟"算出计划之后、真正动刀之前"发生写入）
        """
        self.ensure()
        report = {"files": {}, "archived": 0, "applied": apply, "blocked_by": []}

        def plan() -> tuple[list, list]:
            peers_ids = [p["id"] for p in self.peers()]
            reader_cursors: list[tuple[str, dict]] = []
            for rid in peers_ids:
                cp = self._cursor_path(rid)
                try:
                    cur = json.loads(cp.read_text(encoding="utf-8") or "{}") if cp.exists() else {}
                except json.JSONDecodeError:
                    cur = {}
                reader_cursors.append((rid, cur))

            blockers: list[str] = []
            moves = []
            for sender in list(self._senders()):
                path = self.inbox / f"{sender}.jsonl"
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines(True)
                good = [ln for ln in lines if Message.from_line(ln) is not None]
                if len(good) <= keep_lines:
                    continue
                want_cut = len(good) - keep_lines
                # 发送者自己不算读者（没人读自己的消息）
                pos = [(rid, int(c.get(sender, 0))) for rid, c in reader_cursors
                       if rid != sender]
                safe = min((p for _r, p in pos), default=0)
                if safe == 0:
                    blockers.extend([r for r, p in pos if p == 0])
                    continue
                cut = min(want_cut, safe)
                if cut <= 0:
                    continue
                moves.append((sender, good[:cut], good[cut:]))
            return moves, blockers

        if not apply:
            moves, blockers = plan()
            for sender, moved, _kept in moves:
                report["files"][sender] = len(moved)
                report["archived"] += len(moved)
            report["blocked_by"] = sorted(set(blockers))
            return report

        self._acquire()
        try:
            if _hook is not None:
                _hook(self)                 # 测试注入点
            moves, blockers = plan()        # 锁内重新计算（关键）
            for sender, moved, _kept in moves:
                report["files"][sender] = len(moved)
                report["archived"] += len(moved)
            report["blocked_by"] = sorted(set(blockers))
            if not moves:
                return report

            archive = self.snapshots / f"archive-{time.strftime('%Y%m')}.jsonl.gz"
            old = ""
            if archive.exists():
                with gzip.open(archive, "rt", encoding="utf-8") as f:
                    old = f.read()
            tmp = archive.with_suffix(archive.suffix + ".tmp")
            with gzip.open(tmp, "wt", encoding="utf-8", newline="\n") as f:
                f.write(old)
                for _sender, moved, _kept in moves:
                    f.writelines(moved)
            os.replace(tmp, archive)

            for sender, _moved, kept in moves:
                self._write_atomic_text(self.inbox / f"{sender}.jsonl", "".join(kept))

            for sender, moved, _kept in moves:
                for rid, cur in [(r["id"], self._load_cursor(r["id"])) for r in self.peers()]:
                    if rid == sender or sender not in cur:
                        continue
                    cur[sender] = max(0, int(cur[sender]) - len(moved))
                    self._write_atomic(self._cursor_path(rid), cur)
        finally:
            self._release()
        return report

    # ---------- 长文回收 ----------

    def gc_files(self, apply: bool = False) -> dict:
        """清理 files/ 里已经没人引用的长文。

        删除条件（三条同时满足，缺一不删）：
          ① 文件名对应的消息 id 不在任何 inbox 里（说明已归档或已删）
          ② 该 id 能在某个归档 gz 里查到（说明它确实归档了，不是丢了）
          ③ 文件存在
        只按时间删是错的：可能删掉还没归档的长文。
        """
        self.ensure()
        report = {"checked": 0, "deleted": [], "kept_in_inbox": [], "kept_unknown": []}

        live_ids: set[str] = set()
        for sender in self._senders():
            for m in self._read_file(sender):
                if m.id:
                    live_ids.add(m.id)

        archived_ids: set[str] = set()
        for gz in self.snapshots.glob("archive-*.jsonl.gz"):
            archived_ids |= self._gz_ids(gz)

        for f in sorted(self.files.glob("*.txt")):
            mid = f.stem
            report["checked"] += 1
            if mid in live_ids:
                report["kept_in_inbox"].append(mid)
                continue
            if mid in archived_ids:
                if apply:
                    try:
                        f.unlink()
                    except OSError:
                        continue
                report["deleted"].append(mid)
            else:
                report["kept_unknown"].append(mid)
        if not apply:
            report["deleted"] = []          # dry-run 不谎报
            report["would_delete"] = sorted(
                f.stem for f in self.files.glob("*.txt")
                if f.stem not in live_ids and f.stem in archived_ids)
        return report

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
