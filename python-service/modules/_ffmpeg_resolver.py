"""
R2-fix1 §1.7: 共享 ffmpeg/ffprobe 路径解析器。

规则(按优先级):
  1. 环境变量 FFMPEG_PATH / FFPROBE_PATH 指向可执行文件,且存在且可执行 → 用
  2. 开发模式(非 frozen)允许 shutil.which() 回退到 PATH
  3. 打包模式(frozen)严禁回退到 /opt/homebrew 或 /usr/local/bin
     → 找不到就抛 FileNotFoundError,让上层报错而不是悄悄用 Homebrew 二进制

打包 smoke 通过 PATH=/usr/bin:/bin 强制只允许系统路径,确保使用的是 App 内 bundled 二进制。
"""
from __future__ import annotations

import os
import shutil
import sys


def _is_executable(path: str) -> bool:
    if not path:
        return False
    try:
        return os.path.isfile(path) and os.access(path, os.X_OK)
    except Exception:
        return False


def _resolve_dev(binary_name: str) -> str:
    """开发模式:shutil.which 即可,允许 PATH 解析。"""
    found = shutil.which(binary_name)
    return found or ""


def _resolve_packaged(binary_name: str, env_var: str) -> str:
    """
    打包模式:
      1) 环境变量优先
      2) 否则按打包约定在 sys._MEIPASS / 资源目录下找
      3) 不允许回退到 PATH(Homebrew 路径会被显式排除)
    """
    env_path = os.environ.get(env_var, "").strip()
    if env_path and _is_executable(env_path):
        return env_path

    # PyInstaller onedir 把资源放在 sys._MEIPASS 旁边
    meipass = getattr(sys, "_MEIPASS", None)
    candidates = []
    if meipass:
        candidates.append(os.path.join(meipass, "ffmpeg", "bin", binary_name))
        candidates.append(os.path.join(meipass, "resources", "ffmpeg", "bin", binary_name))
    # 兜底:Modules dir 同级的 ffmpeg/bin
    here = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.normpath(os.path.join(here, "..", "..", "ffmpeg", "bin", binary_name)))
    candidates.append(os.path.normpath(os.path.join(here, "..", "ffmpeg", "bin", binary_name)))

    for c in candidates:
        if _is_executable(c):
            return c
    return ""


def resolve_ffmpeg() -> str:
    """
    返回 ffmpeg 可执行文件绝对路径。
    - packaged (frozen) 模式:FROZEN 优先,严禁 Homebrew
    - dev 模式:shutil.which 回退
    找不到时返回空字符串(由调用方决定是否报错)。
    """
    frozen = getattr(sys, "frozen", False)
    if frozen:
        return _resolve_packaged("ffmpeg", "FFMPEG_PATH")
    # dev
    env_path = os.environ.get("FFMPEG_PATH", "").strip()
    if env_path and _is_executable(env_path):
        return env_path
    return _resolve_dev("ffmpeg")


def resolve_ffprobe() -> str:
    """返回 ffprobe 可执行文件绝对路径。同 resolve_ffmpeg 规则。"""
    frozen = getattr(sys, "frozen", False)
    if frozen:
        return _resolve_packaged("ffprobe", "FFPROBE_PATH")
    env_path = os.environ.get("FFPROBE_PATH", "").strip()
    if env_path and _is_executable(env_path):
        return env_path
    return _resolve_dev("ffprobe")


def require_ffmpeg() -> str:
    """resolve + 缺失时抛 FileNotFoundError,让模块直接 fail-fast。"""
    path = resolve_ffmpeg()
    if not path:
        frozen = getattr(sys, "frozen", False)
        msg = (
            "ffmpeg 不存在。打包模式必须在 App 内 Resources/ffmpeg/bin/ffmpeg; "
            "开发模式请 brew install ffmpeg 或设置 FFMPEG_PATH。"
        )
        if frozen:
            msg = "[R2-fix1] " + msg + " 当前 frozen=True 但未找到 bundled ffmpeg"
        raise FileNotFoundError(msg)
    return path


def require_ffprobe() -> str:
    path = resolve_ffprobe()
    if not path:
        frozen = getattr(sys, "frozen", False)
        msg = (
            "ffprobe 不存在。打包模式必须在 App 内 Resources/ffmpeg/bin/ffprobe; "
            "开发模式请 brew install ffmpeg 或设置 FFPROBE_PATH。"
        )
        if frozen:
            msg = "[R2-fix1] " + msg + " 当前 frozen=True 但未找到 bundled ffprobe"
        raise FileNotFoundError(msg)
    return path