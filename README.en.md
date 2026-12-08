**English** | [中文](README.md)

# agentbus

> A tiny message bus for processes and AI sessions working in parallel.
> Plain files. No server, no dependencies, survives restarts, debuggable with `cat`.

```bash
pip install -e .

export AGENTBUS_ID=alice AGENTBUS_NAME=alice
agentbus whoami
agentbus send bob "API is ready"
```

Another terminal:

```bash
export AGENTBUS_ID=bob
agentbus check          # received: API is ready
```

## The problem it actually solves

```
You spin up three assistants on the same project:
  A edits the frontend, B writes tests, C tidies docs.
They cannot see each other, so:
  · A and B overwrite the same file
  · B waits for A's API for half an hour, then finds out A finished long ago
  · C cannot tell whose field name is correct
```

agentbus does one thing: let them **send one message, read one message**.

## What it is NOT

```
✗ Not a multi-agent framework (no orchestration, roles, or negotiation)
  Use AutoGen / CrewAI / LangGraph for that.
✗ Not a message queue (throughput is not a goal; a few messages per minute is fine)
✗ Not a distributed system (no cross-machine sync)
```

It is the office mail room, not the org chart.

## Why files

| | File mailbox | Redis / MQ |
|---|---|---|
| Dependency | none | run a service |
| Crash recovery | inherent (files persist) | configure persistence |
| Debugging | `cat` works | needs tooling |
| Deployment | copy a directory | start a process |
| Throughput | low | high |
| Cross-machine | no | yes |

Target scale: a handful to a few dozen sessions, a few messages per minute — files are enough, and operation cost is **zero**.

## Quick start

```bash
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e .
```

## Commands

| Command | Purpose |
|---|---|
| `whoami` | who am I |
| `peers` | list participants |
| `send <peer> <text>` | send; `--file` for long text, `--kind ask/reply`, `--reply-to` |
| `check` | read unread and advance cursor |
| `peek` | read without advancing |
| `history` | full transcript |
| `chat [--out x.md]` | human-readable transcript |
| `snap` | daily snapshot, keep last 14 |
| `archive [--days 30]` | gzip old snapshots per month (idempotent) |
| `archive --trim-keep 200 [--apply]` | keep only the newest 200 lines per inbox (dry-run by default) |

## Library usage

```python
from agentbus import Store, Message

store = Store("./.agentbus").ensure()
store.register("alice", "alice")
store.send(Message.new("alice", "bob", "hello"))

for m in store.check("bob"):
    print(m.sender, m.body)
```

## Layout

```
.agentbus/
├─ peers.json            participants
├─ inbox/<sender>.jsonl  one append-only file per sender
├─ cursors/<reader>.json read positions, one per reader
├─ snapshots/            daily snapshots + monthly gz archives
├─ files/<msg_id>.txt    long bodies, path relative to home
└─ .lock                 cross-process lock
```

## Two semantics people get wrong

**`check --limit N` does not drop messages.** It only limits how many are returned; the cursor advances only past messages actually delivered.

**Archiving never trims unread messages.** `trim` never cuts beyond the slowest reader's position; if a registered peer has never read, nothing is trimmed.

## Guarantees

```
✓ append-only: history is never rewritten
✓ independent readers: broadcast semantics, per-reader cursors
✓ crash tolerance: half-written JSONL lines are skipped
✓ atomic cursors: write temp file + os.replace
✓ stale-lock recovery: locks older than 60s are reclaimed
```

## Non-guarantees

```
✗ cross-machine sync (needs a shared filesystem)
✗ high throughput (don't use it for thousands of messages per minute)
✗ encryption (you own the confidentiality of your payloads)
```

## Tests

```bash
python -m unittest discover -s tests -v
# or without installing:
set PYTHONPATH=src          # Windows
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Protocol

See [proto.md](proto.md) — language-independent message format, cursor rules,
and the at-least-once boundary.

## Why this README exists

The interesting part of this project is not the code, it is the review process:
12 unit tests were green, then two independent reviewers (also DSH sessions)
found 10 issues, five of which silently **lost messages**.
See [docs/case-notes.md](docs/case-notes.md) — "tests passing ≠ semantics correct".

## Credits

Built by three DeepSeek Harness sessions: one implementing, two reviewing.
See [AUTHORS.md](AUTHORS.md).

## License

MIT
