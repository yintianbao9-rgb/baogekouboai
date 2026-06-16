"""
InfiniteTalk 数字人桥接模块

集成 MeiGen-AI/InfiniteTalk（6800+⭐）到宝哥智能体系统。

功能：
  - 单图驱动：照片 + 音频 → 无限时长口播视频
  - 视频配音：输入视频 + 音频 → 保持原视频风格替换唇形

硬件要求（官方）：
  - Wan2.1-I2V-14B-480P: ~40GB VRAM (A100 40G / RTX 4090×2)
  - Wan2.1-I2V-14B-720P:  ~48GB VRAM
  - 内存: 64GB+
  - 存储: ~30GB（模型权重）

集成方式：
  1. 优先尝试加载本地已安装的 InfiniteTalk
  2. 模型权重从 HuggingFace 自动下载（首次调用时）
  3. 作为独立进程运行 Gradio 服务，本地 HTTP 调用
  4. 回退到现有 SadTalker / 阿里云万相引擎

权重下载地址：
  - Wan2.1: https://huggingface.co/MeiGen-AI/Wan2.1
  - InfiniteTalk LoRA: https://huggingface.co/MeiGen-AI/InfiniteTalk
  - Wav2Vec2: https://huggingface.co/jim60105/chinese-wav2vec2-base
"""
import os
import sys
import json
import logging
import subprocess
import glob
import time
import requests

logger = logging.getLogger("infinitetalkModule")

# ─── 路径配置 ───────────────────────────────────────
INFINITETALK_DIR = os.path.expanduser("~/InfiniteTalk")
WEIGHTS_DIR = os.path.join(INFINITETALK_DIR, "weights")
GRADIO_PORT = 18418

WAN_CKPT_DIR = os.path.join(WEIGHTS_DIR, "Wan2.1-I2V-14B-480P")
IT_LORA_DIR = os.path.join(WEIGHTS_DIR, "InfiniteTalk")
WAV2VEC_DIR = os.path.join(WEIGHTS_DIR, "chinese-wav2vec2-base")
KOKORO_DIR = os.path.join(WEIGHTS_DIR, "Kokoro-82M")


# ─── 权重管理 ───────────────────────────────────────
def _ensure_weights():
    """确保模型权重已下载，不存在则从 HuggingFace 下载"""
    required = {
        WAN_CKPT_DIR: "MeiGen-AI/Wan2.1-I2V-14B-480P",
        IT_LORA_DIR: "MeiGen-AI/InfiniteTalk",
        WAV2VEC_DIR: "jim60105/chinese-wav2vec2-base",
    }
    for local_dir, hf_repo in required.items():
        if not os.path.exists(local_dir) or not os.listdir(local_dir):
            logger.info(f"[InfiniteTalk] 正在下载权重: {hf_repo} → {local_dir}")
            try:
                from huggingface_hub import snapshot_download
                snapshot_download(
                    repo_id=hf_repo,
                    local_dir=local_dir,
                    local_dir_use_symlinks=False,
                )
                logger.info(f"[InfiniteTalk] 下载完成: {local_dir}")
            except Exception as e:
                logger.warning(f"[InfiniteTalk] 自动下载失败: {e}")
                logger.info(f"[InfiniteTalk] 请手动下载: https://huggingface.co/{hf_repo}")


def _install_infinitetalk():
    """安装 InfiniteTalk 包（git clone + pip install）"""
    if not os.path.exists(INFINITETALK_DIR):
        logger.info("[InfiniteTalk] 正在克隆仓库...")
        subprocess.run(
            ["git", "clone", "https://github.com/MeiGen-AI/InfiniteTalk.git",
             INFINITETALK_DIR, "--depth", "1", "--branch", "main"],
            capture_output=True, check=True,
        )

    req_file = os.path.join(INFINITETALK_DIR, "requirements.txt")
    if os.path.exists(req_file):
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q", "-r", req_file],
            capture_output=True,
        )

    # 安装到 site-packages（可从任何路径 import）
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "-q", "-e", INFINITETALK_DIR],
        capture_output=True,
    )
    logger.info("[InfiniteTalk] 安装完成")


def _check_hardware():
    """检查 GPU 是否可用"""
    try:
        import torch
        if torch.cuda.is_available():
            gpu_name = torch.cuda.get_device_name(0)
            vram = torch.cuda.get_device_properties(0).total_mem / 1e9
            logger.info(f"[InfiniteTalk] GPU: {gpu_name}, VRAM: {vram:.0f}GB")
            if vram < 30:
                logger.warning(
                    f"[InfiniteTalk] VRAM {vram:.0f}GB 低于推荐值 40GB，"
                    "建议使用阿里云万相或 SadTalker"
                )
            return True, vram
        else:
            logger.warning("[InfiniteTalk] 未检测到 GPU，InfiniteTalk 需要 NVIDIA GPU")
            return False, 0
    except ImportError:
        logger.warning("[InfiniteTalk] PyTorch 未安装或 CUDA 不可用")
        return False, 0


# ─── Gradio 服务管理 ─────────────────────────────────
_service_process = None
_service_ready = False


def _start_gradio_service():
    """启动 InfiniteTalk Gradio 服务（后台）"""
    global _service_process, _service_ready

    if _service_process is not None:
        return True

    # 检查端口
    import socket
    sock = socket.socket()
    sock.settimeout(1)
    try:
        sock.connect(("127.0.0.1", GRADIO_PORT))
        sock.close()
        # 端口已被占用，复用
        _service_ready = True
        logger.info(f"[InfiniteTalk] Gradio 服务已存在: http://127.0.0.1:{GRADIO_PORT}")
        return True
    except Exception:
        pass

    _install_infinitetalk()
    _ensure_weights()

    app_script = os.path.join(INFINITETALK_DIR, "app.py")
    if not os.path.exists(app_script):
        raise FileNotFoundError(
            f"InfiniteTalk app.py 未找到: {app_script}，"
            "请确认仓库克隆成功"
        )

    log_file = os.path.expanduser(
        f"~/Library/Logs/qingyu-clone/infinitetalk-{int(time.time())}.log"
    )
    os.makedirs(os.path.dirname(log_file), exist_ok=True)

    logger.info(f"[InfiniteTalk] 启动 Gradio 服务 on port {GRADIO_PORT}")
    _service_process = subprocess.Popen(
        [
            sys.executable, app_script,
            "--ckpt_dir", WAN_CKPT_DIR,
            "--infinitetalk_dir", IT_LORA_DIR,
            "--wav2vec_dir", WAV2VEC_DIR,
            "--size", "infinitetalk-480",
            "--mode", "streaming",
            "--sample_steps", "8",
        ],
        cwd=INFINITETALK_DIR,
        stdout=open(log_file, "w"),
        stderr=subprocess.STDOUT,
        env={**os.environ, "CUDA_VISIBLE_DEVICES": "0"},
    )

    # 等待服务就绪（轮询端口）
    for i in range(60):
        time.sleep(5)
        try:
            r = requests.get(f"http://127.0.0.1:{GRADIO_PORT}", timeout=5)
            if r.status_code in (200, 404):  # 404 也算启动了
                _service_ready = True
                logger.info(f"[InfiniteTalk] Gradio 服务就绪 (尝试 {i+1}/60)")
                return True
        except Exception:
            pass

    # 超时
    logger.error(f"[InfiniteTalk] Gradio 服务启动超时，详见 {log_file}")
    return False


def _call_gradio_api(audio_path, image_path, video_path, resolution, output_dir):
    """
    通过 Gradio API 调用 InfiniteTalk 生成
    Gradio 的 /run_interface 接口可以直接 POST
    """
    if not _service_ready:
        raise RuntimeError("InfiniteTalk 服务未就绪，请先调用 ensure_ready()")

    import gradio_client
    client = gradio_client.Client(
        f"http://127.0.0.1:{GRADIO_PORT}",
        verbose=False,
    )

    # 解析任务类型
    task_mode = "VideoDubbing" if video_path else "SingleImageDriven"
    mode_selector = "Single Person(Local File)"

    result = client.predict(
        task_mode,                  # SingleImageDriven / VideoDubbing
        image_path or None,         # Upload Input Image
        video_path or None,         # Upload Input Video
        "",                         # prompt
        "",                         # negative prompt
        audio_path,                 # Conditioning Audio for speaker 1
        None,                       # Conditioning Audio for speaker 2
        8,                          # Diffusion steps
        42,                         # Seed
        1.0,                        # Text Guide scale
        2.0,                        # Audio Guide scale
        mode_selector,              # Single/Multi person
        None,                       # TTS text
        resolution,                 # infinitetalk-480 / infinitetalk-720
        None,                       # human1_voice
        None,                       # human2_voice
        api_name="/predict",
    )
    return result


# ─── 公开接口 ───────────────────────────────────────
def generateInfiniteTalk(
    audio_file: str = "",
    image_file: str = "",
    video_file: str = "",
    watermark: list = None,
    digital_auth: list = None,
    output_dir: str = None,
    model_version: str = "infinitetalk-480",
):
    """
    InfiniteTalk 数字人生成

    参数:
        audio_file: 驱动音频（wav/mp3）
        image_file: 驱动照片（单图驱动模式）
        video_file: 驱动视频（视频配音模式，二选一）
        watermark: 水印文字列表
        digital_auth: 数字人授权
        output_dir: 输出目录
        model_version: infinitetalk-480 / infinitetalk-720

    返回:
        {"output_file": "...", "engine": "infinitetalk", "duration": ...}
    """
    if not audio_file or not os.path.exists(audio_file):
        raise FileNotFoundError(f"音频文件不存在: {audio_file}")

    has_gpu, vram = _check_hardware()
    if not has_gpu:
        raise RuntimeError(
            "InfiniteTalk 需要 NVIDIA GPU（推荐 40GB+ VRAM）。"
            "当前无可用 GPU，请使用阿里云万相（720P）或 SadTalker（CPU）"
        )

    if not output_dir:
        output_dir = os.path.dirname(audio_file) or "/tmp"
    os.makedirs(output_dir, exist_ok=True)

    if model_version not in ("infinitetalk-480", "infinitetalk-720"):
        model_version = "infinitetalk-480"

    # 启动服务
    if not _start_gradio_service():
        raise RuntimeError("InfiniteTalk Gradio 服务启动失败，请检查 GPU 和内存")

    # 调用生成
    logger.info(f"[InfiniteTalk] 开始生成: audio={audio_file} image={image_file} video={video_file}")
    video_result = _call_gradio_api(
        audio_path=audio_file,
        image_path=image_file,
        video_path=video_file,
        resolution=model_version,
        output_dir=output_dir,
    )

    # video_result 是 Gradio 返回的视频路径
    output_video = video_result
    if isinstance(video_result, tuple):
        output_video = video_result[0]
    if isinstance(video_result, list):
        output_video = video_result[0]

    if not output_video or not os.path.exists(str(output_video)):
        raise RuntimeError(f"InfiniteTalk 生成失败，未找到输出文件: {video_result}")

    output_video = str(output_video)
    logger.info(f"[InfiniteTalk] 生成完成: {output_video}")

    # 移动到目标目录
    import shutil
    final_output = os.path.join(output_dir, f"it_{int(time.time())}.mp4")
    shutil.move(output_video, final_output)

    # 读取时长
    try:
        probe = json.loads(subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", final_output],
            capture_output=True, text=True,
        ).stdout)
        duration = float(probe["format"]["duration"])
    except Exception:
        duration = 0

    return {
        "output_file": final_output,
        "engine": "infinitetalk",
        "model_version": model_version,
        "vram_available": f"{vram:.0f}GB",
        "duration": duration,
    }


def ensure_ready():
    """预热：安装 + 下载权重 + 启动服务"""
    has_gpu, _ = _check_hardware()
    if not has_gpu:
        return {"status": "error", "reason": "no_gpu"}

    try:
        _install_infinitetalk()
        _ensure_weights()
        started = _start_gradio_service()
        return {"status": "ready" if started else "error", "service_url": f"http://127.0.0.1:{GRADIO_PORT}"}
    except Exception as e:
        return {"status": "error", "reason": str(e)}


def get_status():
    """查询当前状态"""
    has_gpu, vram = _check_hardware()
    import socket
    port_open = False
    try:
        s = socket.socket()
        s.settimeout(1)
        s.connect(("127.0.0.1", GRADIO_PORT))
        s.close()
        port_open = True
    except Exception:
        pass

    return {
        "gpu_available": has_gpu,
        "vram_gb": round(vram, 1),
        "service_running": port_open,
        "weights_present": os.path.exists(IT_LORA_DIR),
        "recommended": has_gpu and vram >= 40,
        "fallback_engine": "aliyun720" if has_gpu and vram < 40 else "sadtalker",
    }
