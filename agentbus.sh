#!/bin/sh
# agentbus 免安装启动器（macOS / Linux）
# 用法：./agentbus.sh whoami
HERE=$(cd "$(dirname "$0")" && pwd)
PYTHONPATH="$HERE/src:$PYTHONPATH"
export PYTHONPATH
exec python3 -m agentbus "$@"
