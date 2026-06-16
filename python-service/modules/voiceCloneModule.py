"""
语音克隆 - MiniMax API
文档: https://platform.minimax.io/docs/api-reference/text-to-audio

支持:
1. 预设音色（无需克隆）
2. 自定义克隆音色（上传音频 → voiceClone → voice_id）
"""
import requests
import os
import json
import base64
import time
import sqlite3
import logging

logger = logging.getLogger("voiceCloneModule")

# ─── 预设音色 ───────────────────────────────────────
PRESET_VOICES = {
    "male-qn-qingse": "青涩青年音（男）",
    "male-qn-jingying": "精英青年音（男）",
    "male-qn-badao": "霸道青年音（男）",
    "male-qn-daxuesheng": "大学生青年音（男）",
    "female-shaonv": "少女音（女）",
    "female-yujie": "御姐音（女）",
    "female-tianmei": "甜美女性音（女）",
    "female-youshang": "忧伤女性音（女）",
    "presenter_male": "男性主持人",
    "presenter_female": "女性主持人",
    "cute_boy": "可爱男童",
    "cute_girl": "可爱女童",
    "echo": "回声效果",
    "robot": "机器人",
    # 平台贡献：宝哥克隆音作为公共音色，所有用户可用
    "moss_audio_c3f3f096-58af-11f1-9fc0-0e79d69db2c1": "宝哥（克隆音色）",
}

API_BASE = "https://api.minimax.chat"


def _get_db():
    """返回数据库连接"""
    db_path = os.path.expanduser(
        "~/Library/Application Support/qingyu-clone/qingyu.db"
    )
    return sqlite3.connect(db_path)


def _get_config():
    """从环境变量或数据库读取 MiniMax 配置"""
    key = os.environ.get("MINIMAX_API_KEY") or os.environ.get("MINIMAX_KEY", "")
    gid = os.environ.get("MINIMAX_GROUP_ID", "")
    if not key:
        try:
            conn = _get_db()
            row = conn.execute(
                "SELECT value FROM config WHERE key='minimax_api_key'"
            ).fetchone()
            conn.close()
            if row:
                key = row[0]
        except Exception:
            pass
    if not gid:
        try:
            conn = _get_db()
            row = conn.execute(
                "SELECT value FROM config WHERE key='minimax_group_id'"
            ).fetchone()
            conn.close()
            if row:
                gid = row[0]
        except Exception:
            pass
    return key, gid


def listVoices(user_id: str = None):
    """
    列出所有可用声音（公共预设 + 当前用户自己的克隆）
    返回格式: [{"id": "...", "name": "...", "type": "preset"|"cloned"|"mine"}, ...]
    """
    voices = [
        {"id": voice_id, "name": name, "type": "preset"}
        for voice_id, name in PRESET_VOICES.items()
    ]
    try:
        conn = _get_db()
        # 自动迁移：加 user_id 列
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(voice)").fetchall()]
            if "user_id" not in cols:
                conn.execute("ALTER TABLE voice ADD COLUMN user_id TEXT DEFAULT ''")
                conn.commit()
                logger.info("[voiceClone] voice 表已加 user_id 列")
        except Exception as e:
            logger.warning(f"[voiceClone] user_id 迁移失败: {e}")

        # 只查当前用户的克隆
        if user_id:
            rows = conn.execute(
                "SELECT id, name, description FROM voice WHERE source='minimax_cloned' AND (user_id=? OR user_id='')",
                (user_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, name, description FROM voice WHERE source='minimax_cloned'"
            ).fetchall()
        conn.close()
        for row in rows:
            voices.append({
                "id": row[0],
                "name": row[2] or row[1],
                "type": "cloned",
            })
    except Exception as e:
        logger.warning(f"[voiceClone] 读取克隆音色失败: {e}")
    return voices


def voiceClone(
    audio_path: str,
    voice_name: str = "",
    text: str = "",
    language: str = "zh",
    user_id: str = None,
):
    """
    上传音频克隆声音 → 返回 voice_id

    MiniMax 克隆流程: file_id → voice_clone API → voice_id

    user_id: 声纹归属用户，列表时只显示自己的克隆
    """
    api_key, group_id = _get_config()
    if not api_key:
        raise ValueError("请先设置 MiniMax API Key（在设置页面填写）")

    # Step 1: 上传音频获取 file_id
    upload_url = f"{API_BASE}/v1/files/upload"
    with open(audio_path, "rb") as f:
        resp = requests.post(
            upload_url,
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": (os.path.basename(audio_path), f, "audio/mpeg")},
        )
        resp.raise_for_status()
        file_id = resp.json()["file"]["file_id"]
    logger.info(f"[voiceClone] 上传成功 file_id={file_id}")

    # Step 2: 克隆声音
    voice_id = f"clone_{voice_name or 'custom'}_{int(time.time())}"
    clone_url = f"{API_BASE}/v1/voice_clone"
    body = {
        "file_id": file_id,
        "voice_id": voice_id,
        "text": text or "这是一个测试音频用于声音克隆",
        "language": language,
        "model": "speech-02-hd",
    }
    if group_id:
        body["group_id"] = group_id

    resp = requests.post(
        clone_url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=body,
        timeout=120,
    )
    resp.raise_for_status()
    result = resp.json()
    logger.info(f"[voiceClone] 克隆成功 voice_id={result.get('voice_id')}")

    # 存入 voice 表（按 user_id 归属）
    final_voice_id = result.get("voice_id", voice_id)
    if final_voice_id:
        try:
            conn = _get_db()
            # 迁移：加 user_id 列
            try:
                cols = [r[1] for r in conn.execute("PRAGMA table_info(voice)").fetchall()]
                if "user_id" not in cols:
                    conn.execute("ALTER TABLE voice ADD COLUMN user_id TEXT DEFAULT ''")
                    conn.commit()
            except Exception:
                pass
            conn.execute("""
                INSERT OR REPLACE INTO voice
                (id, name, description, audio_path, source, user_id, updated_at)
                VALUES (?, ?, ?, ?, 'minimax_cloned', ?, datetime('now'))
            """, (final_voice_id, voice_name or "克隆音色", voice_name or "我的克隆音色", audio_path, user_id or ''))
            conn.commit()
            conn.close()
        except Exception as e:
            logger.warning(f"[voiceClone] 存 DB 失败: {e}")

    return {
        "voice_id": final_voice_id,
        "file_id": file_id,
        "status": result.get("status", "success"),
    }


def soundClone(
    text: str = "",
    prompt_text: str = "",
    prompt_audio_path: str = "",
    output_path: str = "",
    speed: float = 1.0,
    voice_id: str = "male-qn-qingse",
    model: str = "speech-02-hd",
    emotion: str = "",
    volume: float = 1.0,
    pitch: int = 0,
    sample_rate: int = 32000,
    bitrate: int = 128000,
):
    """
    MiniMax TTS 语音合成

    参数:
        voice_id: 预设音色 ID 或克隆后的 voice_id
        model: speech-02-hd（高清）/ speech-02-turbo（快速）
        emotion: happy / sad / angry / fearful / disgusted / surprised / neutral
    """
    if not text:
        raise ValueError("text 不能为空")

    api_key, group_id = _get_config()
    if not api_key:
        raise ValueError("请先设置 MiniMax API Key（在设置页面填写）")

    if not output_path:
        out_dir = os.path.dirname(prompt_audio_path) or "/tmp"
        output_path = os.path.join(out_dir, f"tts_{int(time.time())}.mp3")
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    body = {
        "model": model,
        "text": text,
        "stream": False,
        "voice_setting": {
            "voice_id": voice_id,
            "speed": speed,
            "vol": volume,
            "pitch": pitch,
        },
        "audio_setting": {
            "sample_rate": sample_rate,
            "bitrate": bitrate,
            "format": "mp3",
            "channel": 1,
        },
    }
    if emotion:
        body["voice_setting"]["emotion"] = emotion
    if group_id:
        body["group_id"] = group_id

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    logger.info(f"[soundClone] voice={voice_id} model={model} speed={speed}")
    resp = requests.post(
        f"{API_BASE}/v1/t2a_v2",
        headers=headers,
        json=body,
        timeout=60,
    )
    resp.raise_for_status()
    result = resp.json()

    err_code = result.get("base_resp", {}).get("status_code")
    if err_code != 0:
        raise RuntimeError(
            f"MiniMax API 错误: {result.get('base_resp', {}).get('status_msg', 'unknown')}"
        )

    audio_hex = result.get("data", {}).get("audio", "")
    if not audio_hex:
        raise RuntimeError(f"响应中无音频数据，keys={list(result.get('data', {}).keys())}")

    audio_bytes = bytes.fromhex(audio_hex)
    with open(output_path, "wb") as f:
        f.write(audio_bytes)

    # 读取时长
    duration = _get_duration(output_path)
    subtitles = result.get("data", {}).get("subtitle", [])
    logger.info(f"[soundClone] 完成: {output_path} ({duration:.1f}s)")

    return {
        "output_path": output_path,
        "duration": duration,
        "subtitles": subtitles,
        "voice_id": voice_id,
        "model": model,
    }


def _get_duration(path):
    """获取音频文件时长"""
    if path.endswith(".mp3"):
        try:
            from mutagen.mp3 import MP3
            return MP3(path).info.length
        except Exception:
            pass
    try:
        probe = subprocess_run_json(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", path]
        )
        return float(probe["format"]["duration"])
    except Exception:
        return 0.0


def subprocess_run_json(args):
    import subprocess
    r = subprocess.run(args, capture_output=True, text=True)
    return json.loads(r.stdout)
