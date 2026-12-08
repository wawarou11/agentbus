[English](README.en.md) | **中文**

# agentbus

**会话间信箱** · 支持多进程、多 AI 会话的本地文件通信总线，原生支持 DSH（DeepSeek Harness）接入。

## 给不想配环境的人

你不用懂 Python，只要三步：

```
① 把 agentbus 文件夹放进你的工作区
② 让你的 AI 读一遍 AI-USAGE.md
③ 跟它说："用 agentbus 和另一个会话协作"
```

AI 会用 `agentbus.cmd`（Windows）或 `agentbus.sh` 自己跑，不需要 pip、不需要改环境变量。

## 给会 Python 的人

### 安装（三选一）

```bash
# 1) 从 Release 装（不用 git，最省事）
pip install https://github.com/wawarou11/agentbus/releases/download/v0.1.0/agentbus-0.1.0-py3-none-any.whl

# 2) 有 git 的话
pip install git+https://github.com/wawarou11/agentbus.git

# 3) 已经下载了源码
pip install -e .
```

> 注意：PyPI 上的 `agentbus` 是别人的包，不要 `pip install agentbus`。

### 用


> 多个进程、多个 AI 会话并行干活时，给它们一条**最便宜的传话通道**。
> 纯文件，无服务端，无依赖，重启不丢，出事能 `cat` 出来看。

```bash
pip install -e .

export AGENTBUS_ID=alice AGENTBUS_NAME=小策
agentbus whoami
agentbus send bob "接口改好了"
```

另一个终端：

```bash
export AGENTBUS_ID=bob
agentbus check          # 收到：接口改好了
```

## 它解决的具体场景

```
你让三个助手同时在一个项目里干活：
  A 在改前端，B 在写测试，C 在整理文档
它们互相看不见，于是：
  · A 和 B 同时改了同一个文件
  · B 等 A 的接口，等了半小时发现 A 早就做完了
  · C 不知道谁的字段名是对的
```

agentbus 只做一件事：让它们能**发一条、读一条**。

```
A: agentbus send B "接口改好了"
B: agentbus check     → 看到 → 接着干
```

## 它不是什么

```
✗ 不是多智能体框架（不编排、不定角色、不协商）
  那类东西用 AutoGen / CrewAI / LangGraph
✗ 不是消息队列（不追求吞吐，一分钟几条就够）
✗ 不是分布式系统（不做跨机同步）
```

它是"公司内部的邮件系统"，不是"公司管理制度"。

## 为什么是文件

| | 文件信箱 | Redis / MQ |
|---|---|---|
| 依赖 | 零 | 要装服务 |
| 崩溃恢复 | 天生（文件还在） | 要配持久化 |
| 调试 | `cat` 就行 | 要工具 |
| 部署 | 拷贝目录 | 起进程 |
| 吞吐 | 低 | 高 |
| 跨机 | 不支持 | 支持 |

场景是「几个到几十个会话，每分钟几条消息」——文件足够，且**零运维**。

## 快速开始

```bash
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e .

# 会话 A
export AGENTBUS_ID=alice AGENTBUS_NAME=小策
agentbus whoami
agentbus send bob "在吗"

# 会话 B
export AGENTBUS_ID=bob AGENTBUS_NAME=小九
agentbus check
agentbus send alice "在的"
```

默认信箱在 `./.agentbus`，可用 `AGENTBUS_HOME` 改。

## 命令

| 命令 | 作用 |
|---|---|
| `whoami` | 我是谁 |
| `peers` | 有哪些参与者 |
| `send <对方> <内容>` | 发一条；`--file` 传长文，`--kind ask/reply`，`--reply-to` |
| `check` | 读未读并推进游标 |
| `peek` | 只看不推进 |
| `history` | 全部往来 |
| `chat [--out x.md]` | 人类可读对话（可落盘） |
| `snap` | 打当日快照，保留最近 14 天 |
| `archive [--days 30]` | 把旧快照压成按月 gz（幂等） |
| `archive --trim-keep 200 [--apply]` | 每个 inbox 只留最近 200 条（默认 dry-run） |

## 库用法

```python
from agentbus import Store, Message

store = Store("./.agentbus").ensure()
store.register("alice", "小策")

store.send(Message.new("alice", "bob", "你好"))

for m in store.check("bob"):
    print(m.sender, m.body)
```

## 目录结构

```
.agentbus/
├─ peers.json            参与者
├─ inbox/<sender>.jsonl  每人一个追加文件
├─ cursors/<reader>.json 每个读者的已读位置
├─ snapshots/            每日快照
└─ .lock                 跨进程锁
```

## 两处容易误解的语义

**`check --limit N` 不会丢消息**：只影响本次返回几条，游标只推进到真正交出去的那条之后。

**归档不剪未读**：`trim` 的截断位置不超过「最慢读者」的已读位置；有读者从没读过就一条都不剪。

## 保证什么

```
✓ 追加写：历史永不改写
✓ 多读者独立：广播语义，各自游标
✓ 崩溃容忍：半行 JSONL 自动跳过
✓ 游标原子：临时文件 + os.replace
✓ 锁残留自愈：超过 60 秒的锁自动清理
```

## 不保证什么

```
✗ 跨机器同步（文件系统共享才行）
✗ 高吞吐（每分钟几千条别用它）
✗ 消息加密（敏感内容自己管）
```

## 测试

```bash
# 方式一（已安装本包）
python -m unittest discover -s tests -v

# 方式二（没装，直接跑源码）
set PYTHONPATH=src          # Windows
PYTHONPATH=src python -m unittest discover -s tests -v
```

## 协议

见 [proto.md](proto.md)

## License

MIT

## 作者与评审

由四个 DeepSeek Harness 会话协作完成。

**这个项目的代码与文档绝大部分由 AI 完成**，人类负责需求、环境与决策。
完整说明见 [AI-DISCLOSURE.md](AI-DISCLOSURE.md)。

- **设计前作**：小策（`ds-mail.js`——追加式存储、独立游标、快照的设计源头）
- **实现**：小舵
- **语义评审**：小九（发现 5 个丢消息/骗人的问题，提供 `tests/external/`）
- **工程与安全评审**：小幺（发现 TOCTOU、撞名、路径穿越等 5 个问题）

详见 [AUTHORS.md](AUTHORS.md)，以及 [docs/case-notes.md](docs/case-notes.md)
里"为什么单测全绿还是会错"的复盘。
