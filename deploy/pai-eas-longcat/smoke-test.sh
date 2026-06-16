#!/usr/bin/env bash
# LongCat-Video-Avatar-1.5 冒烟测试脚本
# 用途：在任意带 A100-40G 的云服务器上，一键跑通最小 demo 验证质量
# 用法：bash smoke-test.sh
# 预计耗时：30-60 分钟（其中下载模型 20-40 分钟，推理 2-5 分钟）

set -e
set -o pipefail

# ─── 颜色 ───
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log() { echo -e "${GREEN}[$(date +%H:%M:%S)]${NC} $1"; }
warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }
err() { echo -e "${RED}[ERROR]${NC} $1"; exit 1; }

# ─── 环境检查 ───
log "Step 0: 环境检查"

if ! command -v nvidia-smi &> /dev/null; then
    err "nvidia-smi 不在，请确认在 GPU 实例上跑"
fi

GPU_MEM=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | head -1)
log "GPU 显存: ${GPU_MEM} MB"

if [ "$GPU_MEM" -lt 38000 ]; then
    warn "显存 < 38GB，强烈建议用 A100-40G 或以上"
fi

# ─── 路径 ───
WORK_DIR="${WORK_DIR:-/root/longcat-test}"
mkdir -p "$WORK_DIR"
cd "$WORK_DIR"

# ─── Step 1: 装依赖 ───
log "Step 1: 检查/装 Python 依赖"
if ! python3 -c "import torch" 2>/dev/null; then
    log "装 PyTorch 2.6.0+cu124（约 3GB，3-5 分钟）"
    pip install --quiet torch==2.6.0+cu124 torchvision torchaudio \
        --index-url https://download.pytorch.org/whl/cu124
fi

if ! python3 -c "import flash_attn" 2>/dev/null; then
    log "装 flash_attn（编译需要 5-10 分钟）"
    pip install --quiet flash_attn==2.7.4.post1 --no-build-isolation
fi

# ─── Step 2: 克隆仓库 ───
log "Step 2: 克隆 LongCat-Video 仓库"
if [ ! -d "LongCat-Video" ]; then
    git clone --depth 1 https://github.com/meituan-longcat/LongCat-Video.git
fi
cd LongCat-Video
pip install --quiet -r requirements.txt

# ─── Step 3: 装 ffmpeg 等系统依赖 ───
log "Step 3: 装系统依赖"
if ! command -v ffmpeg &> /dev/null; then
    apt-get update -qq && apt-get install -y -qq ffmpeg libsndfile1
fi

# ─── Step 4: 下载模型权重 ───
log "Step 4: 下载 LongCat-Video-Avatar-1.5 权重（约 30GB，20-40 分钟）"
mkdir -p weights
if [ ! -d "weights/LongCat-Video-Avatar-1.5" ] || [ -z "$(ls -A weights/LongCat-Video-Avatar-1.5 2>/dev/null)" ]; then
    # 国内用 ModelScope 镜像更快
    if pip show modelscope &> /dev/null; then
        log "用 ModelScope 镜像下载"
        python3 -c "
from modelscope import snapshot_download
snapshot_download('meituan-longcat/LongCat-Video-Avatar-1.5', local_dir='./weights/LongCat-Video-Avatar-1.5')
"
    else
        log "用 HuggingFace 下载（国内可能慢）"
        pip install --quiet huggingface_hub
        python3 -c "
import os
os.environ['HF_HUB_ENABLE_HF_TRANSFER'] = '1'
from huggingface_hub import snapshot_download
snapshot_download('meituan-longcat/LongCat-Video-Avatar-1.5', local_dir='./weights/LongCat-Video-Avatar-1.5')
"
    fi
else
    log "权重已存在，跳过下载"
fi

# ─── Step 5: 准备测试输入 ───
log "Step 5: 准备测试输入"
mkdir -p input
TEST_IMAGE="${TEST_IMAGE:-input/test.jpg}"
TEST_AUDIO="${TEST_AUDIO:-input/test.wav}"

if [ ! -f "$TEST_IMAGE" ]; then
    warn "未提供 TEST_IMAGE（$TEST_IMAGE），用仓库自带 demo"
    TEST_IMAGE="assets/avatar/test_image.jpg"
fi
if [ ! -f "$TEST_AUDIO" ]; then
    warn "未提供 TEST_AUDIO（$TEST_AUDIO），用仓库自带 demo"
    TEST_AUDIO="assets/avatar/test_audio.wav"
fi

INPUT_JSON="input/test_input.json"
cat > "$INPUT_JSON" <<EOF
{
    "prompt": "A person speaking naturally with clear facial expressions and natural head movements.",
    "cond_image": "${TEST_IMAGE}",
    "audio": "${TEST_AUDIO}"
}
EOF

log "输入配置："
cat "$INPUT_JSON"
echo

# ─── Step 6: 跑推理 ───
log "Step 6: 跑推理（AI2V 模式：音频+图片→视频）"
log "预计 2-5 分钟..."

OUTPUT_DIR="output_$(date +%Y%m%d_%H%M%S)"
mkdir -p "$OUTPUT_DIR"

# 先尝试单卡 INT8，看 OOM 不 OOM
GPU_COUNT=$(nvidia-smi --query-gpu=name --format=csv,noheader | wc -l)
log "检测到 ${GPU_COUNT} 张 GPU"

# 决定 nproc_per_node
NPROC=1
CP_SIZE=1
if [ "$GPU_COUNT" -ge 2 ]; then
    NPROC=2
    CP_SIZE=2
fi

START_TIME=$(date +%s)
torchrun --nproc_per_node=$NPROC run_demo_avatar_single_audio_to_video.py \
    --context_parallel_size=$CP_SIZE \
    --checkpoint_dir=./weights/LongCat-Video-Avatar-1.5 \
    --stage_1=ai2v \
    --input_json="$INPUT_JSON" \
    --use_distill --model_type avatar-v1.5 --use_int8 \
    --output_dir="$OUTPUT_DIR" 2>&1 | tee "run_$(date +%Y%m%d_%H%M%S).log"

END_TIME=$(date +%s)
DURATION=$((END_TIME - START_TIME))

# ─── Step 7: 输出检查 ───
log "Step 7: 检查输出"
echo
echo "═══════════════════════════════════════"
echo "  🎉 冒烟测试完成！"
echo "═══════════════════════════════════════"
echo "  耗时：${DURATION} 秒"
echo "  输出目录：$(pwd)/${OUTPUT_DIR}"
echo "  日志：$(pwd)/run_*.log"
echo
echo "生成的文件："
ls -lh "$OUTPUT_DIR" 2>/dev/null || warn "无输出文件"
echo
echo "下一步："
echo "  1. 用 SCP 把 output 目录下载到本地："
echo "     scp -r root@<server>:${WORK_DIR}/LongCat-Video/${OUTPUT_DIR} ./"
echo "  2. 打开视频看质量（5-10 秒短片，音画同步？）"
echo "  3. 把视频发给 Claude 评估："
echo "     - 唇形对不对"
echo "     - 表情自不自然"
echo "     - 头部有没有鬼畜"
echo "═══════════════════════════════════════"
