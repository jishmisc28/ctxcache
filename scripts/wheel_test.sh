#!/usr/bin/env bash
# Build the wheel, install it in an empty environment, and use it as a new user would.
# usage: scripts/wheel_test.sh [python version]
set -euo pipefail
cd "$(dirname "$0")/.."
version=${1:-3.12}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
uv build -q --out-dir "$work/dist"
uv venv -q --python "$version" "$work/env"
uv pip install -q --python "$work/env/bin/python" "$work"/dist/ctxcache-*.whl anthropic openai
cp -r examples/first-test "$work/app"
cd "$work/app"
run() { # expected exit code, command...
  local want=$1 got=0; shift
  "$@" > "$work/out" 2>&1 || got=$?
  if [ "$got" != "$want" ]; then cat "$work/out"; echo "FAILED: wanted exit $want, got $got: $*"; exit 1; fi
  echo "ok ($got): ${*##*/}"
}
bin="$work/env/bin"
run 0 "$bin/ctxcache" test -- "$bin/python" healthy.py
run 1 "$bin/ctxcache" test -- "$bin/python" broken.py
run 1 "$bin/ctxcache" test requests.jsonl
run 1 "$bin/ctxcache" test --save before.jsonl -- "$bin/python" broken.py
run 0 "$bin/ctxcache" test --save after.jsonl -- "$bin/python" fixed.py
run 4 "$bin/ctxcache" verify before.jsonl after.jsonl
run 0 "$bin/ctxcache" providers anthropic
run 0 "$bin/ctxcache" demo
run 0 "$bin/ctxcache" doctor healthy.py
run 1 "$bin/ctxcache" doctor broken.py
echo "wheel test passed on Python $version"
