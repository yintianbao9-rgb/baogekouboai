#!/usr/bin/env bash
# R2-B Python runtime 构建脚本
#
# 步骤:
#   1) 在 .build/python-runtime-venv 新建干净 venv(必须)
#   2) 只装 requirements-runtime.txt(避免 2.4GB 开发 venv 整包)
#   3) 装 pyinstaller
#   4) pyinstaller 打 qingyu_server.spec
#   5) 检查产物大小
#   6) 起服务并验证 /health
#
# 用法:
#   bash scripts/build-python-runtime.sh
#
# 退出码:
#   0  构建成功 /health 验证通过
#   10 依赖装失败
#   20 pyinstaller 失败
#   30 runtime 启动后 /health 没回青羽签名
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJECT_ROOT"

BUILD_DIR="$PROJECT_ROOT/.build"
RUNTIME_VENV="$BUILD_DIR/python-runtime-venv"
RUNTIME_OUT="$BUILD_DIR/python-runtime/qingyu-python-service"
LOG_DIR="$BUILD_DIR/runtime-build-logs"
mkdir -p "$BUILD_DIR" "$LOG_DIR"
LOG="$LOG_DIR/build-$(date +%Y%m%d-%H%M%S).log"

PYTHON_BIN="$(command -v python3)"
if [[ -z "$PYTHON_BIN" ]]; then
  echo "FATAL: 系统找不到 python3" >&2
  exit 10
fi

echo "[build-py-runtime] python: $PYTHON_BIN"
echo "[build-py-runtime] log:   $LOG"

# 1) 干净 venv
if [[ -d "$RUNTIME_VENV" ]]; then
  echo "[build-py-runtime] 复用 $RUNTIME_VENV (耗时 venv)"
else
  echo "[build-py-runtime] 创建 $RUNTIME_VENV ..."
  "$PYTHON_BIN" -m venv "$RUNTIME_VENV" 2>&1 | tee -a "$LOG" || exit 10
fi

# 2) 装 runtime 依赖
echo "[build-py-runtime] 装 runtime 依赖 ..."
"$RUNTIME_VENV/bin/pip" install --upgrade --quiet pip 2>&1 | tee -a "$LOG" || exit 10
"$RUNTIME_VENV/bin/pip" install --quiet -r "$PROJECT_ROOT/python-service/requirements-runtime.txt" 2>&1 | tee -a "$LOG" || exit 10

# 3) 装 pyinstaller
echo "[build-py-runtime] 装 pyinstaller ..."
"$RUNTIME_VENV/bin/pip" install --quiet "pyinstaller>=6.0" 2>&1 | tee -a "$LOG" || exit 10

# 4) 打包
echo "[build-py-runtime] pyinstaller 开始 ..."
PROJECT_ROOT="$PROJECT_ROOT" \
  "$RUNTIME_VENV/bin/pyinstaller" --noconfirm --clean --workpath "$BUILD_DIR/pyi-work" \
    --distpath "$BUILD_DIR/python-runtime" \
    "$PROJECT_ROOT/python-service/qingyu_server.spec" 2>&1 | tee -a "$LOG" || exit 20

# 5) 大小检查(BSD du 兼容,不依赖 GNU 的 -b flag)
SIZE_KB=$(du -sk "$RUNTIME_OUT" | awk '{print $1}')
SIZE_BYTES=$((SIZE_KB * 1024))
SIZE_MB=$(echo "scale=1; $SIZE_BYTES / 1024 / 1024" | bc 2>/dev/null || echo "?")
echo "[build-py-runtime] runtime 大小: ${SIZE_MB} MB at $RUNTIME_OUT"
echo "$SIZE_BYTES" > "$LOG_DIR/runtime-size-bytes.txt"

if [[ "$SIZE_BYTES" -gt $((500 * 1024 * 1024)) ]]; then
  echo "WARN: runtime > 500MB (>${SIZE_MB}MB),按 R2-B §4.4 需要列出前 20 个最大依赖并继续精简"
  du -ah "$RUNTIME_OUT" | sort -hr | head -20
fi

# 6) 启服务并验证 /health
HEALTH_PORT=${HEALTH_PORT:-15899}
TEST_DATA_DIR="$BUILD_DIR/runtime-smoke-userdata"
TEST_MODULES_DIR="$PROJECT_ROOT/python-service/modules"
TEST_FFMPEG="$BUILD_DIR/ffmpeg/bin/ffmpeg"
TEST_FFPROBE="$BUILD_DIR/ffmpeg/bin/ffprobe"

echo "[build-py-runtime] smoke test:启动 + /health ..."
QINGYU_APP_DATA_DIR="$TEST_DATA_DIR" \
QINGYU_JOB_DB="$TEST_DATA_DIR/db/jobs.db" \
QINGYU_MAIN_DB="$TEST_DATA_DIR/db/qingyu.db" \
QINGYU_PROVIDER_DB="$TEST_DATA_DIR/db/provider_accounts.db" \
QINGYU_PROJECT_DB="$TEST_DATA_DIR/db/projects.db" \
LOG_DIR="$TEST_DATA_DIR/logs" \
PYTHON_MODULES_DIR="$TEST_MODULES_DIR" \
FFMPEG_PATH="$TEST_FFMPEG" \
FFPROBE_PATH="$TEST_FFPROBE" \
"$RUNTIME_OUT/qingyu-python-service" --host 127.0.0.1 --port "$HEALTH_PORT" \
  > "$LOG_DIR/runtime-stdout.log" 2> "$LOG_DIR/runtime-stderr.log" &
SMOKE_PID=$!

trap 'kill $SMOKE_PID 2>/dev/null || true; wait $SMOKE_PID 2>/dev/null || true' EXIT

# 等 30 秒
for i in {1..30}; do
  sleep 1
  if curl -fsS --max-time 2 "http://127.0.0.1:$HEALTH_PORT/health" > "$LOG_DIR/health.json" 2>/dev/null; then
    echo "[build-py-runtime] /health 已就绪:"
    cat "$LOG_DIR/health.json" | python3 -m json.tool | tee -a "$LOG"
    grep -q "qingyu-python-service" "$LOG_DIR/health.json" || {
      echo "FATAL: /health 缺 qingyu-python-service 签名" >&2
      kill $SMOKE_PID
      exit 30
    }
    echo "[build-py-runtime] ✓ 构建 + smoke 通过"
    exit 0
  fi
done

echo "FATAL: 30s 内 /health 未就绪" >&2
echo "--- stderr tail ---" >&2
tail -50 "$LOG_DIR/runtime-stderr.log" >&2 || true
kill $SMOKE_PID 2>/dev/null || true
exit 30
