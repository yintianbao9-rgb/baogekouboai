# LongCat-Video-Avatar-1.5 推理环境
# 基础镜像：PyTorch 2.6.0 + CUDA 12.4 + cuDNN
FROM nvidia/cuda:12.4.1-cudnn-devel-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1
ENV HF_HOME=/root/.cache/huggingface
ENV MODELSCOPE_CACHE=/root/.cache/modelscope

# 系统依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.10 python3-pip python3.10-venv \
    git wget curl ffmpeg libsndfile1 libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 升级 pip
RUN python3 -m pip install --upgrade pip setuptools wheel

# PyTorch 2.6.0+cu124（先用 CPU 版占位，安装时再下 CUDA 版）
RUN pip install --no-cache-dir \
    torch==2.6.0+cu124 torchvision==0.21.0+cu124 torchaudio==2.6.0+cu124 \
    --index-url https://download.pytorch.org/whl/cu124

# 复制仓库
COPY . /app/LongCat-Video
WORKDIR /app/LongCat-Video

# Python 依赖
RUN pip install --no-cache-dir -r requirements.txt
RUN pip install --no-cache-dir flash_attn==2.7.4.post1 --no-build-isolation

# 容器启动时跑冒烟脚本
ENTRYPOINT ["/bin/bash"]
