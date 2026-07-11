"""
Fake Pipeline - R1 测试模式 (VITE_FAKE_E2E=1)

提供两个稳定的、可在浏览器无付费跑通的占位接口:
  - rewrite_text(text)        → 固定改写结果,不调 LLM
  - synthesize_audio(text, dir) → 本地 ffmpeg 生成 2-4 秒有效 WAV/MP3

约束:
  - 仅当 VITE_FAKE_E2E=1 时被前端启用
  - 不读用户 HeyGen Key
  - 不扣积分
  - 输出能被 ffprobe 读取
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import time
import uuid

logger = logging.getLogger("fakePipelineModule")

FAKE_FPS = 24000  # 24kHz mono wav

_DEFAULT_APP_DATA = os.path.expanduser(
    "~/Library/Application Support/qingyu-clone"
)
APP_DATA_DIR = os.environ.get("QINGYU_APP_DATA_DIR", _DEFAULT_APP_DATA)


def _which_ffmpeg() -> str:
    candidates = [
        shutil.which("ffmpeg"),
        "/opt/homebrew/bin/ffmpeg",
        "/usr/local/bin/ffmpeg",
    ]
    for c in candidates:
        if c and os.path.exists(c):
            return c
    return ""


def _which_ffprobe() -> str:
    candidates = [
        shutil.which("ffprobe"),
        "/opt/homebrew/bin/ffprobe",
        "/usr/local/bin/ffprobe",
    ]
    for c in candidates:
        if c and os.path.exists(c):
            return c
    return ""


def rewrite_text(text: str) -> dict:
    """
    返回稳定改写结果。不调 LLM,纯字符串模板。
    浏览器测试时不能调真实 LLM(没配 Key),所以这里给一个固定但合理的改写。
    """
    base = (text or "").strip()
    if not base:
        return {"success": False, "error": "原文为空"}

    rewrite = (
        f"【Fake E2E 改写稿】\n"
        f"你听过没有？{base[:24]}\n"
        f"今天就用 30 秒给你讲明白。\n"
        f"第一，{base[:18]}其实没那么复杂。\n"
        f"第二，按今天讲的步骤做，你也能出片。\n"
        f"赶紧点赞收藏，下次不迷路。"
    )
    return {
        "success": True,
        "rewritten": rewrite,
        "provider": "fake_pipeline",
        "engine": "fake_llm",
    }


def synthesize_audio(text: str, output_dir: str = "") -> dict:
    """
    用 ffmpeg lavfi 生成 3 秒 440Hz 正弦波 WAV,确保 ffprobe 能读。
    文本只是参与命名,不参与音频内容(避免需要 TTS 资源)。
    """
    ffmpeg = _which_ffmpeg()
    if not ffmpeg:
        return {"success": False, "error": "ffmpeg 不存在,请先 brew install ffmpeg"}

    out_dir = output_dir or os.path.join(APP_DATA_DIR, "fake_audio")
    os.makedirs(out_dir, exist_ok=True)

    out_path = os.path.join(out_dir, f"fake_tts_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}.wav")
    duration = 3.0  # 任务书硬指标要求 2-10 秒

    args = [
        ffmpeg, "-y",
        "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}:sample_rate={FAKE_FPS}",
        "-c:a", "pcm_s16le",
        "-ac", "1",
        out_path,
    ]
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=30)
        if proc.returncode != 0:
            return {"success": False, "error": f"ffmpeg 失败: {(proc.stderr or '')[-200:]}"}
    except Exception as e:
        return {"success": False, "error": f"ffmpeg 异常: {e}"}

    if not os.path.exists(out_path):
        return {"success": False, "error": "ffmpeg 未产出文件"}

    # ffprobe 验证
    ffprobe = _which_ffprobe()
    actual_dur = duration
    if ffprobe:
        try:
            probe = json.loads(subprocess.run(
                [ffprobe, "-v", "quiet", "-print_format", "json", "-show_format", out_path],
                capture_output=True, text=True, timeout=10,
            ).stdout)
            actual_dur = float(probe.get("format", {}).get("duration") or duration)
        except Exception:
            pass

    return {
        "success": True,
        "output_path": out_path,
        "duration": actual_dur,
        "provider": "fake_pipeline",
        "engine": "fake_tts",
    }


def is_fake_mode() -> dict:
    """
    给前端轮询:当前是否处于 fake 模式(由 env VITE_FAKE_E2E 决定)。

    服务端无法直接读到 VITE_FAKE_E2E(那是构建时变量),
    但前端会在请求时显式传 fake_mode=True,这里只是暴露状态查询能力。
    """
    return {
        "success": True,
        "fake_mode": True,
        "note": "Fake Pipeline 仅用于 VITE_FAKE_E2E=1 测试",
    }