"""
Fake HeyGen Provider — 端到端测试用,不调用真实 HeyGen。

C1+C2+Fake HeyGen E2E 第一轮目标:
  - 不消耗 HeyGen 积分
  - 走完整状态机:submit → poll → download
  - 输出真实可播放 MP4(用 ffmpeg 把音频拼到 720x1280 彩色背景)
  - 默认 8-10 秒短测试,方便快速验收

通过 primary_engine == 'fake_heygen' 走这个 provider,
通过 feature == 'digital_human_heygen_fake' 或 engine 'fake_heygen' 路由。
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import time
import uuid
from typing import Any

logger = logging.getLogger("fakeHeygenModule")

# ── 公共配置 ────────────────────────────────────────
FAKE_HEIGHT = 1280
FAKE_WIDTH = 720
FAKE_FPS = 24
DEFAULT_TEST_DURATION = 8.0  # 秒 - C6 任务书要求的 8-10 秒范围

_DEFAULT_APP_DATA = os.path.expanduser(
    "~/Library/Application Support/qingyu-clone"
)
APP_DATA_DIR = os.environ.get("QINGYU_APP_DATA_DIR", _DEFAULT_APP_DATA)


def _fixture_dir() -> str:
    base = os.environ.get(
        "QINGYU_FAKE_FIXTURE_DIR",
        os.path.join(APP_DATA_DIR, "fake_heygen"),
    )
    os.makedirs(base, exist_ok=True)
    return base


# 测试可调用：清掉路径缓存，重新读环境变量
def reset_db_path():
    global APP_DATA_DIR
    APP_DATA_DIR = os.environ.get("QINGYU_APP_DATA_DIR", _DEFAULT_APP_DATA)


def _which_ffmpeg() -> str:
    """locate ffmpeg; test on macOS first, fall back to PATH."""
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


def _probe_duration(path: str) -> float:
    ffprobe = _which_ffprobe()
    if not ffprobe or not os.path.exists(path):
        return 0.0
    try:
        out = subprocess.run(
            [ffprobe, "-v", "quiet", "-print_format", "json",
             "-show_format", path],
            capture_output=True, text=True, timeout=10,
        )
        if out.returncode == 0:
            data = json.loads(out.stdout or "{}")
            return float(data.get("format", {}).get("duration") or 0.0)
    except Exception:
        pass
    return 0.0


def _make_fixture_mp4(
    output_file: str,
    audio_file: str = "",
    duration: float = DEFAULT_TEST_DURATION,
    title: str = "Fake HeyGen Test",
) -> dict:
    """
    生成一张 720x1280 的彩色背景(竖版) + 可选音轨的 MP4 fixture。
    用 lavfi color source + drawbox,纯本地 ffmpeg 调用,不依赖网络/外网资源。
    不依赖 libfreetype(drawtext 在某些 ffmpeg 里没编译)。
    """
    ffmpeg = _which_ffmpeg()
    if not ffmpeg:
        return {
            "success": False,
            "error": "ffmpeg 不存在,请先 brew install ffmpeg",
        }

    actual_dur = duration
    if audio_file and os.path.exists(audio_file):
        audio_dur = _probe_duration(audio_file)
        if audio_dur > 1.0:
            actual_dur = max(2.0, min(duration, audio_dur + 0.5))
    actual_dur = float(max(2.0, min(actual_dur, 30.0)))

    os.makedirs(os.path.dirname(output_file) or ".", exist_ok=True)

    # 用 drawbox 画上下两块色块做标识,不需要 drawtext/freetype
    # 上半:深灰背景;中下:紫色色块标记 "FAKE HEYGEN"
    vf_chain = (
        f"drawbox=x=0:y=ih-200:w=iw:h=200:color=0x9333ea@0.45:t=fill,"
        f"drawbox=x=0:y=0:w=iw:h=80:color=0x22c55e@0.4:t=fill,"
        f"drawbox=x=(iw-160)/2:y=ih-160:w=160:h=80:color=white@0.7:t=fill"
    )

    args = [
        ffmpeg, "-y",
        "-f", "lavfi", "-i",
        f"color=c=0x1f2937:s={FAKE_WIDTH}x{FAKE_HEIGHT}:r={FAKE_FPS}:d={actual_dur}",
    ]
    if audio_file and os.path.exists(audio_file):
        args += [
            "-i", audio_file,
            "-filter_complex", f"[0:v]{vf_chain}[v]",
            "-map", "[v]",
            "-map", "1:a",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k",
            "-shortest",
            "-t", str(actual_dur),
            output_file,
        ]
    else:
        args += [
            "-vf", vf_chain,
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-t", str(actual_dur),
            output_file,
        ]

    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=120)
        if proc.returncode != 0:
            return {
                "success": False,
                "error": f"ffmpeg 失败: {(proc.stderr or '')[-300:]}",
            }
    except Exception as e:
        return {"success": False, "error": f"ffmpeg 异常: {e}"}

    if not os.path.exists(output_file):
        return {"success": False, "error": "ffmpeg 未产出文件"}

    return {
        "success": True,
        "output_file": output_file,
        "duration": actual_dur,
        "width": FAKE_WIDTH,
        "height": FAKE_HEIGHT,
        "size": os.path.getsize(output_file),
    }


# ── 模拟 HeyGen API 形状 ─────────────────────────────────
def get_status(user_id: str | None = None) -> dict:
    """同真实 heygenProviderModule.get_status 的形状,但 configured=True,key 是 fake 标记。"""
    return {
        "success": True,
        "configured": True,
        "provider": "fake_heygen",
        "api_key_masked": "fake****test",
        "account_name": "Fake HeyGen (E2E)",
        "message": "Fake HeyGen Provider 已就绪(测试模式)",
        "saved_profiles": [
            {
                "id": "fake_profile_default",
                "name": "Fake 数字人(默认)",
                "avatar_id": "fake_avatar_default",
                "voice_id": "",
                "aspect_ratio": "9:16",
                "preview_url": "",
            }
        ],
    }


def save_account(*args, **kwargs) -> dict:
    """Fake:保存什么 Key 都视为成功,但不真存。"""
    return {
        "success": True,
        "id": f"fake_acct_{int(time.time() * 1000)}",
        "api_key_masked": "fake****test",
        "account_name": kwargs.get("account_name", "Fake HeyGen"),
        "message": "Fake HeyGen:不需要真实 Key",
    }


def delete_account(*args, **kwargs) -> dict:
    return {"success": True, "deleted": 1, "provider": "fake_heygen"}


def list_avatar_profiles(*args, **kwargs) -> dict:
    return {
        "success": True,
        "profiles": [
            {
                "id": "fake_profile_default",
                "name": "Fake 数字人(默认)",
                "avatar_id": "fake_avatar_default",
                "voice_id": "",
                "aspect_ratio": "9:16",
                "preview_url": "",
            }
        ],
        "count": 1,
    }


def list_avatars(*args, **kwargs) -> dict:
    return {
        "success": True,
        "avatars": [
            {
                "avatar_id": "fake_avatar_default",
                "name": "Fake Avatar (E2E)",
                "preview_url": "",
                "gender": "neutral",
                "type": "library",
            }
        ],
        "count": 1,
    }


def list_voices(*args, **kwargs) -> dict:
    return {"success": True, "voices": [], "count": 0}


def save_avatar_profile(*args, **kwargs) -> dict:
    return {
        "success": True,
        "id": "fake_profile_default",
        "name": kwargs.get("name", "Fake"),
        "avatar_id": kwargs.get("avatar_id", "fake_avatar_default"),
        "voice_id": kwargs.get("voice_id", ""),
        "aspect_ratio": kwargs.get("aspect_ratio", "9:16"),
    }


def delete_avatar_profile(*args, **kwargs) -> dict:
    return {"success": True, "deleted": 1}


def test_connection(*args, **kwargs) -> dict:
    return {
        "success": True,
        "api_key_masked": "fake****test",
        "message": "Fake HeyGen 永远连通",
    }


def submit_video(
    script_text: str = "",
    audio_file: str = "",
    avatar_id: str = "",
    voice_id: str = "",
    title: str = "",
    aspect_ratio: str = "9:16",
    user_id: str | None = None,
    **kwargs: Any,
) -> dict:
    """同步生成 MP4(本地快,不等云),并返回 provider_job_id。"""
    if not avatar_id:
        return {"success": False, "error": "avatar_id 必填"}
    if not script_text and not audio_file:
        return {"success": False, "error": "script_text 或 audio_file 至少要一个"}

    fixture_dir = _fixture_dir()
    job_id = f"fake_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"
    output_file = os.path.join(fixture_dir, f"{job_id}.mp4")

    res = _make_fixture_mp4(
        output_file=output_file,
        audio_file=audio_file,
        duration=DEFAULT_TEST_DURATION,
        title=title or "Fake HeyGen",
    )
    if not res.get("success"):
        return res

    return {
        "success": True,
        "provider_job_id": job_id,
        "provider": "fake_heygen",
        "raw": {"fake": True, "duration": res["duration"]},
    }


def get_video_status(provider_job_id: str, user_id: str | None = None, **kwargs) -> dict:
    """Fake:直接返回 completed + fixture 文件路径(因为本地同步生成了)。"""
    if not provider_job_id:
        return {"success": False, "error": "provider_job_id 必填"}
    fixture_file = os.path.join(_fixture_dir(), f"{provider_job_id}.mp4")
    if not os.path.exists(fixture_file):
        return {"success": False, "error": "fixture 文件不存在,可能未先 submit_video"}
    duration = _probe_duration(fixture_file)
    return {
        "success": True,
        "provider_job_id": provider_job_id,
        "status": "completed",
        "video_url": f"file://{fixture_file}",
        "duration": duration,
        "error": "",
    }


def download_video(
    video_url: str,
    output_dir: str,
    filename: str = "",
    user_id: str | None = None,
    **kwargs,
) -> dict:
    """Fake:把本地 fixture 复制到 output_dir,假装是下载。"""
    if video_url.startswith("file://"):
        src = video_url[len("file://"):]
    else:
        src = video_url
    if not os.path.exists(src):
        return {"success": False, "error": f"fixture 不存在: {src}"}
    os.makedirs(output_dir, exist_ok=True)
    if not filename:
        filename = f"fake_heygen_{int(time.time())}.mp4"
    if not filename.lower().endswith(".mp4"):
        filename += ".mp4"
    dst = os.path.join(output_dir, filename)
    try:
        shutil.copyfile(src, dst)
    except Exception as e:
        return {"success": False, "error": f"复制失败: {e}"}
    return {
        "success": True,
        "output_file": dst,
        "size": os.path.getsize(dst),
        "video_url": video_url,
    }


def generate_digital_human_job(
    script_text: str = "",
    audio_file: str = "",
    avatar_id: str = "",
    voice_id: str = "",
    output_dir: str = "",
    title: str = "",
    aspect_ratio: str = "9:16",
    user_id: str | None = None,
    timeout_seconds: int = 60,
    poll_interval: int = 1,
    **kwargs,
) -> dict:
    """apiQueueModule 调度器用的统一包装。"""
    if not output_dir:
        output_dir = _fixture_dir()
    sub = submit_video(
        script_text=script_text, audio_file=audio_file,
        avatar_id=avatar_id, voice_id=voice_id,
        title=title or "Fake HeyGen", aspect_ratio=aspect_ratio,
        user_id=user_id,
    )
    if not sub.get("success"):
        return sub
    pid = sub["provider_job_id"]

    # 短轮询一次(本地同步生成,通常就 completed 了)
    deadline = time.time() + max(20, int(timeout_seconds))
    last = {}
    while time.time() < deadline:
        time.sleep(max(1, int(poll_interval)))
        last = get_video_status(pid, user_id=user_id)
        if last.get("status") == "completed":
            break
        if last.get("status") == "failed":
            return {"success": False, "error": last.get("error", "failed"), "provider_job_id": pid}
    if last.get("status") != "completed":
        return {"success": False, "error": "fake 轮询超时", "provider_job_id": pid}

    dl = download_video(
        video_url=last["video_url"],
        output_dir=output_dir,
        filename=f"{pid}.mp4",
        user_id=user_id,
    )
    if not dl.get("success"):
        return {"success": False, "error": dl.get("error"), "provider_job_id": pid}

    return {
        "success": True,
        "output_file": dl["output_file"],
        "provider": "fake_heygen",
        "provider_job_id": pid,
        "video_url": last["video_url"],
        "size": dl.get("size", 0),
        "duration": last.get("duration", DEFAULT_TEST_DURATION),
    }


# ── 一次性生产一条可复用 fixture(给 C6 测试做兜底) ──
def make_demo_fixture(output_dir: str = "", duration: float = DEFAULT_TEST_DURATION) -> dict:
    """生成一个 *没有音频* 的演示 fixture,用于 C6 的"输出文件存在"断言。"""
    out_dir = output_dir or _fixture_dir()
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"fake_demo_{int(time.time())}.mp4")
    return _make_fixture_mp4(out, audio_file="", duration=duration, title="Fake HeyGen Demo")