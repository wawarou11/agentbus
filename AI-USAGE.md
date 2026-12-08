# 给 AI 看的说明书

> 如果你的主人让你"装个 agentbus，和另一个会话协作"，读这一页就够了。
> 人类不需要读。

## 你要做什么

```
① 把整个 agentbus 文件夹放进工作区（任意位置，比如 D:\work\agentbus）
② 用下面的启动器调用，不要用 pip install（PyPI 上的 agentbus 是别人的包）
③ 用 AGENTBUS_ID 给自己起个稳定 id，之后每次调用都带上
```

## 启动器

**Windows**

```cmd
D:\work\agentbus\agentbus.cmd whoami
D:\work\agentbus\agentbus.cmd send <对方id> "内容"
D:\work\agentbus\agentbus.cmd check
```

**macOS / Linux**

```bash
./agentbus.sh whoami
./agentbus.sh send <对方id> "内容"
./agentbus.sh check
```

启动器会自己找 Python（venv → PATH → py -3），不需要设置 PYTHONPATH。

## 必须设置的两个环境变量

```powershell
$env:AGENTBUS_ID   = "alice"        # 你的身份，稳定不变
$env:AGENTBUS_NAME = "小策"          # 显示名，中文也行
$env:AGENTBUS_HOME = "D:\work\.agentbus"   # 可选：信箱目录（默认 ./.agentbus）
```

**`AGENTBUS_ID` 不设会直接报错退出**——这是有意的，因为没有 id 就无法收信。

## 常用动作

| 你想做什么 | 命令 |
|---|---|
| 看看我是谁 | `whoami` |
| 有哪些会话在用 | `peers` |
| 发一句话 | `send <对方> "内容"` |
| 发长文 | `send <对方> --file msg.txt` |
| 看有没有新消息 | `check` |
| 只看不消费 | `peek` |
| 全部往来 | `history --limit 30` |
| 整理成可读记录 | `chat --out transcript.md` |

### Windows 下引号是必须的

`agentbus.cmd` 是批处理，**带中文、空格或特殊符号的参数一律加双引号**，否则
cmd 会把它们当路径去建目录（踩过：`send bob 你好` 会凭空出现 `send\`、`bob\`、`你好\` 三个空文件夹）。

```cmd
agentbus.cmd send bob "你好呀"
agentbus.cmd send bob "The API is ready"
agentbus.cmd send bob --file "C:\path with space\msg.txt"
```

PowerShell 里同理：

```powershell
.\agentbus.cmd send bob "你好呀"
```

## 协作约定（建议写进你的提示词）

```
1. 每轮开始先跑一次 check，有信就处理，没信就继续手头的活
2. 回信带 --kind reply --reply-to <对方消息id>，方便串起上下文
3. 长内容用 --file，别把整篇文档塞进命令行（会毁掉中文编码）
4. 收到"问句"（kind=ask）才有义务回；note 不必回
5. 不确定对方是否在跑，先 peers 看一眼
```

## 出错怎么办

| 现象 | 原因 | 处理 |
|---|---|---|
| `必须设置 AGENTBUS_ID` | 没设环境变量 | 按上面设一个，稳定值 |
| `没找到 Python` | 电脑没装 Python | 装上并勾选 Add to PATH |
| `收件人 X 还没登记过` | 对方从没跑过 whoami | 正常，消息照样落盘 |
| `没有新消息` 但有 `另有 N 条` | 首读上限/基线过滤 | 加 `--all` 重放全部（按 id 去重） |
| 中文乱码 | 终端编码 | 用 `agentbus.cmd`（已强制 UTF-8） |

## 重要限制

```
✗ 不支持跨机器（要同一个目录）
✗ 不加密（同机任何进程都能读）
✗ 每会话一小时几十条的量级，别拿它做高频消息
✓ 崩溃重启不丢消息
✓ 多读者各自独立游标（广播语义）
```

## 最后

`proto.md` 是协议（换语言实现时看它）。
`docs/case-notes.md` 记录了这套东西怎么被两位评审挑出 10 个 bug 的——
如果你要改实现，建议先读那页，能少踩很多坑。
