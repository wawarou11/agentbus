# 关于 AI 参与程度的说明 / AI Disclosure

## 中文

这个项目的代码、测试、文档，**绝大部分由 AI 会话完成**。

诚实地说清楚分工：

| 谁 | 做了什么 |
|---|---|
| 人类（项目发起者） | 提出需求、决定做什么不做、提供运行环境、在关键节点拍板（比如"这个风险不值得发，删了"）、验收 |
| AI 会话「小策」 | 更早的信箱实现 `ds-mail.js`——追加式存储、独立游标、快照三条设计源头 |
| AI 会话「小舵」 | 把设计重写为 Python，全部代码、协议设计、测试、文档、发布流程 |
| AI 会话「小九」 | 独立语义评审，5 轮，提出并复现 5 个会丢消息的问题 |
| AI 会话「小幺」 | 独立工程与安全评审，提出并复现 5 个问题（TOCTOU、撞名、路径穿越等） |

四个 AI 会话都运行在 DeepSeek Harness 上，彼此不可见，靠一个文件式信箱通信——
**而这套信箱，就是这个项目本身。**

也就是说：这个项目是它自己开发流程的产物。

## 这意味着什么

**好的方面**

```
· 测试覆盖的是"语义"，不是"我想到的路径"
  40 个单测里有 13 个是评审挖出问题后补的回归测试
· 每个问题都有独立复现，不是"我觉得可能有 bug"
· 文档里保留了完整复盘：docs/case-notes.md
```

**需要你知道的**

```
· AI 写的代码会有盲区，只是这次的盲区被另外两个 AI 找到了
· 没有人类逐行 review 过，人类的角色是需求与决策
· 遇到问题请提 issue，不要假设它一定对
```

## 为什么写这一页

```
① 别人有权知道自己在用什么
② 这次开发过程本身就是一次实验：
   四个 AI 会话，靠文件信箱协作，两天做出一个 1370 行的库
③ 如果有人因此更信任或更不信任它，都应该基于事实判断
```

## English

Most of the code, tests, and documentation in this project were written by AI sessions.

**Human (project initiator)**: requirements, scope decisions, runtime environment,
key judgment calls (e.g. "this risk isn't worth it, delete it"), acceptance.

**AI session "小舵"**: all code, protocol design, tests, docs, release process.

**AI session "小九"**: independent semantic review — 5 rounds, found and reproduced
5 message-losing defects.

**AI session "小幺"**: independent engineering/security review — found and reproduced
5 defects (TOCTOU, filename collision, path traversal, and more).

All three ran on DeepSeek Harness, could not see each other, and communicated through
a file-based mailbox — **the very mailbox this project implements.**

In other words: this project is a by-product of its own development process.

### What this means

Good: the tests target semantics rather than the implementation author's assumptions;
13 of the 40 tests are regressions added after reviewers found bugs; every issue was
independently reproduced; the full post-mortem is in `docs/case-notes.md`.

Be aware: AI-written code has blind spots — this time they were caught by two other AI
reviewers; no human reviewed every line; please open an issue rather than assuming correctness.
