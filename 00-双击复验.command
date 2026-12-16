#!/bin/zsh
set -e
cd -- "$(/usr/bin/dirname -- "$0")"
page=$(/usr/bin/env python3 -B replay_judge.py)
printf '复验结果：%s\n' "$page"
/usr/bin/open "$page"
