#!/usr/bin/env bash
# Install every tool the published results cover, at the same versions, into .tools/.
# Needs uv, git, and network access to PyPI and GitHub. Installs nothing globally.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p .tools

make_env() { # name, packages...
  local name=$1; shift
  [ -x ".tools/$name/bin/python" ] || uv venv -q --python 3.13 ".tools/$name"
  uv pip install -q --python ".tools/$name/bin/python" "$@"
}

make_env ctxcache-dev -e .. "anthropic==2.25.0" "openai==3.76.1" &
make_env ctxcache-0.4.6 "ctxcache==0.4.6" &
make_env prefixwise "prefixwise==0.19.0" "anthropic==2.25.0" "openai==3.76.1" &
make_env langchain "langchain==1.7.1" "langchain-anthropic==1.9.3" &
make_env litellm "litellm==1.115.1" &
wait

if [ ! -d .tools/agent-prompt-cache-bench ]; then
  git clone -q https://github.com/Prognosticate-X/agent-prompt-cache-bench .tools/agent-prompt-cache-bench
fi
git -C .tools/agent-prompt-cache-bench checkout -q 59623de
echo "ready: pcc run --systems systems.toml --out results/mine"
