#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"

_CLI_HOST="${HOST:-}"
_CLI_PORT="${PORT:-}"
if [ -f ".env" ]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
fi

HOST="${_CLI_HOST:-${HOST:-127.0.0.1}}"
PORT="${_CLI_PORT:-${PORT:-3053}}"
export PUBLIC_EVENT_BASE_URL="${PUBLIC_EVENT_BASE_URL:-https://culture.citygenius.top}"
PY_BIN="$(command -v python3.12 || command -v python3)"

echo "=========================================="
echo " 文化活动策划和报名助手 (#24)"
echo "=========================================="

if [ ! -d ".venv" ]; then
  echo "[1/3] 创建 Python 虚拟环境 (.venv)..."
  if command -v uv >/dev/null 2>&1; then
    uv venv .venv --python "$PY_BIN" >/dev/null
  else
    "$PY_BIN" -m venv .venv
  fi
fi
# shellcheck disable=SC1091
source ".venv/bin/activate"

echo "[2/3] 安装并校验依赖..."
if command -v uv >/dev/null 2>&1; then
  uv pip install --python .venv/bin/python -r requirements.txt --quiet
else
  python -m pip install --disable-pip-version-check -r requirements.txt -q
fi

echo "[3/3] 校验本地引擎与数据模块..."
python -c "import fastapi, PIL, pydantic; print('Core engine OK')"

if [ -z "${LLM_API_KEY:-}" ] && [ -z "${OPENDESIGN_API_KEY:-}" ]; then
  echo "[提示] 未检测到 LLM_API_KEY / OPENDESIGN_API_KEY，调用大模型接口将显式提示暂不可用。请在 .env 中配置后重试。"
fi

echo ""
echo "服务已就绪:"
echo "  访问地址: http://${HOST}:${PORT}/"
echo "  健康检查: http://${HOST}:${PORT}/api/health"
echo ""

exec python server.py --host "$HOST" --port "$PORT"
