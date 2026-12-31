#!/bin/bash
# PR 을 합쳐도 되는지 정하는 검사. CI 와 Stop 훅이 같은 파일을 쓴다.
# 새로 클론한 Ubuntu 에서 그대로 돈다: bash scripts/check.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
export PYTHONUTF8=1

find_python() {
  for p in .venv/bin/python .venv/Scripts/python.exe; do
    [ -x "$p" ] && { echo "$p"; return; }
  done
}

PY="$(find_python)"
if [ -z "$PY" ]; then
  # Windows 의 python3 는 실행되지 않는 스토어 연결일 수 있어, 실제로 도는 쪽을 고른다.
  for p in python3 python; do
    "$p" -c "" 2>/dev/null && { "$p" -m venv .venv || exit 1; break; }
  done
  PY="$(find_python)"
  [ -n "$PY" ] || { echo "FAILED: Python 을 찾지 못했다"; exit 1; }
fi

# requirements.txt 가 바뀌었을 때만 다시 설치한다. 매번 설치하면 Stop 훅이 느려진다.
STAMP=.venv/.requirements.installed
if ! cmp -s requirements.txt "$STAMP"; then
  "$PY" -m pip install -q --disable-pip-version-check -r requirements.txt || exit 1
  cp requirements.txt "$STAMP"
fi

failed=0
run() {
  echo "== $*"
  "$@" || { echo "FAILED: $*"; failed=1; }
}

# e2e 는 실제 사이트에 접속하므로 뺀다. 자동 검사가 남의 서버에 반복 부하를 주면 안 된다.
run "$PY" -m pytest -q -k "not e2e"
run "$PY" scripts/sync_domain_list.py --check
run "$PY" scripts/sync_codex_mirror.py --check

exit "$failed"
