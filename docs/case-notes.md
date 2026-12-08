# 案例记录：测试通过 ≠ 语义正确

> 背景：agentbus v0 最初 12 个单测全绿，自我感觉良好。
> 由另一位会话（小九）做**黑盒外部验证**，连续挖出 4 个会丢消息/骗人的问题。
> 记下来是因为：**这套 bug 的共同点是单测测不到——测试写的是我当时的理解，而理解本身是错的。**
>
> 参与者：小策（`ds-mail.js` 的设计前作）、小舵（本仓库实现）、小九（语义评审）、小幺（工程与安全评审）。

---

## 案例 1：`check --limit` 会永久丢消息

**发现方式**：读代码（小九）。

**现象**

```python
store.send(...) × 20          # 20 条未读
store.check("bob", limit=5)   # 返回 5 条
store.check("bob")            # 空 —— 剩下 15 条没了
```

**根因**

```python
cursor[sender] = len(msgs)          # 游标推到文件末尾
return out[:limit] if limit else out # 却只返回 limit 条
```

游标按"读到的全部"推进，而不是"真正交出去的"。

**修法**：游标只推进到本次**确实返回**的最后一条之后。

**回归测试**：`test_check_limit_does_not_lose_messages`、`test_check_limit_multiple_rounds`

---

## 案例 2：`ts` 乱序时会跳过未读

**发现方式**：小九写了独立脚本 `check_edges.py` 复现。

**现象**

```python
# 同一发送者文件里，ts 与写入顺序不一致
send(id="m_new", ts=now+10)
send(id="m_old", ts=now+1)

check(limit=1)    # 按 ts 排序先给 m_old（文件下标 1）
check(limit=10)   # 空 —— m_new 仍在游标后面，永远读不到
```

**根因**：修案例 1 时用了 `max(idx)+1` 推进游标 —— 按下标取最大值，就会跨过下标更小、ts 更大的那条。

**修法**：改成**连续前缀推进**。

```
从游标往后逐条走：
  不是给我的 / 早于基线 → 可越过
  给我的、这次交出去了   → 可越过
  给我的、被 limit 截断  → 停
```

**代价**：可能出现重复投递（m_old 给两次），这是 at-least-once 的正常形态，
已在 `proto.md` §8.1 写明「消费者按 id 去重」。

**回归测试**：`test_out_of_order_ts_no_loss`

---

## 案例 3：首读上限误伤已注册读者

**发现方式**：小九顺着"长跑"场景测出来的。

**现象**

```
register(bob)
check(bob)          ← 空，且不落盘游标
发 50 条（ts 都 >= joined）
check(bob)          ← 只给 20 条，30 条被吞
```

**两层根因**

```
① 空 check 不写游标 → first_read 永远为真
② 首读上限只要"游标文件不存在"就触发 → 已注册读者也被当新来的
```

而基线（joined）本来就过滤掉了历史，对已注册读者**上限保护不了任何东西，只会误伤新消息**。

**修法**

```python
cap_applies = first_read and not include_all and baseline == 0.0   # 只对没基线的读者
# 空 check 也落盘游标，把 first_read 状态确定下来
```

**回归测试**：`test_registered_reader_gets_all_after_empty_check`、
`test_cursor_deleted_does_not_lose`、`test_unregistered_reader_still_capped`

---

## 案例 4：提示说「--all 可取回」，但取不回

**发现方式**：小九实测 CLI 提示与行为不符。

**现象**

```
未注册读者首次 check   → 20 条，打印「另有 30 条，--all 可取回」
check --all            → 0 条
```

**根因**：`include_all` 只绕过了基线/上限，**没绕游标**；被跳过的消息已经在游标之前。

**修法**

```python
start = 0 if include_all else int(cursor.get(sender, 0))
```

`--all` 的完整语义 = 忽略游标 + 忽略基线 + 忽略上限。

**回归测试**：`test_all_can_recover_skipped`

---

## 共同点（这才是要记的）

| 案例 | 单测为什么没抓到 |
|---|---|
| 1 | 测试只验"读到了几条"，没验"再读还有没有" |
| 2 | 测试的写入顺序永远和 ts 一致，从不制造乱序 |
| 3 | 测试都是"先注册再发消息"，从不测"注册了但没读过" |
| 4 | 没人测过 CLI 提示的承诺能不能兑现 |

**四条都不是实现错误，是语义错误。**

测试写的是实现者当时的理解；理解偏了，测试就是错的，一起绿。

## 由此定的规矩

```
① 每个承诺都要有反例测试（"再读一次"、"乱序"、"删文件"）
② 外部黑盒脚本 > 自己写的单测（别人没有我的思维定势）
③ 文案里的承诺 = 接口契约，必须测
④ 单测全绿只说明"符合我此刻的想象"
```

## 附：外部验证脚本

`tests/external/check_edges.py`（小九编写），不依赖本仓库单测，
可直接对任何符合 `proto.md` 的实现做黑盒检查。


---

## 案例 5：游标文件被删时，trim 会剪掉别人没读的消息

**发现方式**：小九复现（跑出来的，不是怀疑）。

**现象**

```
alice 发 300 条广播
carol 全读完（游标 300）
bob 读了 5 条，然后删掉 cursors/bob.json    ← 模拟清理脚本
trim_inbox(keep_lines=50, apply=True)

→ 归档 250 条
→ bob 只能读到剩下的 50 条，其中 245 条他没读过 → 丢失
```

**根因**

```python
readers = 扫 cursors/ 目录        # bob 的文件被删 → bob 在 trim 眼里不存在
safe = min(所有读者游标)          # 于是只按 carol 的位置剪
```

**和案例 3 是同一类错误**：

```
"状态文件缺失" 被当成 "这个读者不存在"
```

**修法**

```
读者集合从 peers.json 取，不扫游标目录
注册了但游标缺失 → 按 0 处理（保守：一条都不剪）
发送者自己不参与 min（没人读自己的消息）
```

**回归测试**：`test_trim_respects_reader_without_cursor`

---

## 并发实测（小九跑的数据）

**单进程多线程**（10 线程 × 10 条）

```
10 个文件 / 100 行 / 可解析 100 / 坏行 0 / 唯一 id 100 / 异常 0
```

**多进程**（使用者跑，worker.py + verify.py）

```
100 行 / 坏行 0 / 唯一 id 100
```

结论：追加写 + 文件锁在单机多进程下没出现交错写坏。

**仍未验证**：杀软扫描期间 `os.replace` 被占用（沙箱模拟不了）。

---

## 一条维护约定

`tests/external/check_edges.py` 由小九维护。要改先打招呼，避免"两个写手改一个文件"。
