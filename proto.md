# agentbus 消息协议 v0

语言无关的最小协议。任何语言只要遵循本文件，就能和本库互通。

## 1. 布局

```
<home>/
  peers.json                      参与者登记
  inbox/<sender_id>.jsonl         每个发送者一个文件
  cursors/<reader_id>.json           每个读者一个文件
  snapshots/<yyyymmdd>.jsonl      每日快照
  .lock                           互斥锁（可选，见 §4）
```

`<id>` 只允许 `[A-Za-z0-9_.-]`，长度 ≤ 64。

## 2. 消息（JSONL，一行一条）

```json
{"id":"m_9f3c1a2b","sender":"alice","recipient":"bob","ts":1796700000.12,
 "kind":"note","body":"你好","file":null,"reply_to":null}
```

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| id | string | 是 | 全局唯一；建议 `m_` + 16 hex |
| sender | string | 是 | 发送者 id（= 文件名） |
| recipient | string | 是 | 接收者 id，`*` 表示广播 |
| ts | number | 是 | Unix 秒（浮点，允许小数） |
| kind | string | 否 | `note`(默认) / `ask` / `reply` |
| body | string | 否 | 正文；长文可只放摘要 |
| file | string\|null | 否 | 长文所在文件路径（相对 home） |
| reply_to | string\|null | 否 | 回复的消息 id |

编码：UTF-8，不转义中文（`ensure_ascii=False`）。

## 3. 写入规则

1. **只追加**：只允许在 `inbox/<sender>.jsonl` 末尾写一行，禁止改写已有行。
2. **整行原子**：一次写入必须包含完整一行（含换行），不能分段写。
3. **落盘**：写完 `flush` + `fsync`（可选但推荐）。
4. **并发**：多写者可持有 `<home>/.lock` 互斥；不持锁时只允许单写者。

### 3.1 唯一例外：显式归档

「禁止改写已有行」有一处例外：

```
仅在 trim（apply=True）时允许重写 inbox 文件，
且必须同时满足：持锁、只剪「所有读者都已读」的部分、同步回退所有游标
```

实现方若不支持归档，可以完全忽略这条，不影响互通。

## 4. 锁

```
创建 .lock（O_CREAT|O_EXCL），写入 pid；完成写入后删除
拿不到锁时轮询等待，默认 5 秒超时
锁文件 mtime 超过 60 秒视为残留，可强删
```

## 5. 读取规则

```
reader 对每个 sender 维护一个整数 offset（已读行数）
unread = 所有 sender 文件中 [offset:] 且 recipient ∈ {reader, "*"} 的行
check  = 读 unread → 推进并持久化 offset
peek   = 读 unread → 不推进
```

**解析失败的行（半行、坏 JSON、缺必填字段）一律跳过，不阻断。**

## 6. 游标文件

```json
{"alice": 12, "carol": 3}
```

写入必须原子：写 `<file>.tmp` → `os.replace(tmp, file)`。

## 7. 快照

```
snapshots/<yyyymmdd>.jsonl = 当日全部消息（按 ts 排序的合并视图）
仅用于归档/回放；读取方不应依赖快照推进游标
```

## 8. 语义边界

```
at-least-once：崩溃可能造成重复读
因此消费者应当按 message.id 去重
```

### 8.1 允许的重复

游标按「连续前缀」推进（见 §5），因此当同一发送者文件里 `ts` 与写入顺序不一致时，
可能出现：本次交付了下标较大的消息，但下标较小的那条尚未交付——
于是下一次读取会把下标较大的那条**再交付一次**。

这是 at-least-once 的正常形态，**不是丢消息**；消费者按 `id` 去重即可。

### 8.2 首次读取的丢弃规则

**已注册读者（有 joined 时间）不会触发首读上限**：加入前的历史由基线过滤，
加入后的消息全部投递。删掉游标文件也不会少给。

**未注册读者**（无基线）适用：

```
最多交付 FIRST_READ_CAP(20) 条，其余丢弃；--all 可取回
```

实现方应把「跳过了多少条」告知调用者（本库提供 `Store.last_skipped`，CLI 会打印提示）。

## 9. 兼容性

```
新增字段：允许，读取方忽略未知字段
删除/改名字段：必须升 v1
```

## 10. 最小实现检查表

实现方至少要能：

```
[ ] 追加写一行
[ ] 读取 [offset:] 的行
[ ] 跳过坏行
[ ] 原子写游标
[ ] 按 recipient 过滤（含 *）
[ ] 广播给多个读者各一次
```
