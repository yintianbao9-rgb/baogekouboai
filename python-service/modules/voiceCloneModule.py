"""
语音克隆 - MiniMax API
文档: https://platform.minimax.io/docs/api-reference/text-to-audio
"""
import requests, os, json, base64, hashlib, time


# MiniMax 预设声音列表（无需克隆，直接用 voice_id）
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
}

API_BASE = "https://api.minimax.chat"
TTS_GROUP_ID = ""  # 从控制台获取，留空自动使用默认


def _get_api_key():
    """从 config 获取 MiniMax API Key"""
    # 先尝试环境变量，再尝试配置文件
    key = os.environ.get("MINIMAX_API_KEY", "") or os.environ.get("MINIMAX_KEY", "")
    if key:
        return key
    # 从数据库配置读取（由 Electron 写入）
    config_path = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")
    try:
        import sqlite3
        conn = sqlite3.connect(config_path)
        row = conn.execute("SELECT value FROM config WHERE key='minimax_api_key'").fetchone()
        conn.close()
        if row:
            return row[0]
    except:
        pass
    return ""


def _get_group_id():
    """获取 Group ID"""
    gid = os.environ.get("MINIMAX_GROUP_ID", "")
    if gid:
        return gid
    try:
        import sqlite3
        conn = sqlite3.connect(os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db"))
        row = conn.execute("SELECT value FROM config WHERE key='minimax_group_id'").fetchone()
        conn.close()
        if row:
            return row[0]
    except:
        pass
    return ""


def listVoices():
    """列出所有可用声音"""
    voices = [{"id": k, "name": v, "type": "preset"} for k, v in PRESET_VOICES.items()]
    # 也列出已克隆的声音（从数据库）
    try:
        import sqlite3
        conn = sqlite3.connect(os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db"))
        rows = conn.execute("SELECT id, name, description FROM voice WHERE source='minimax_cloned'").fetchall()
        conn.close()
        for row in rows:
            voices.append({"id": row[1], "name": row[2] or row[1], "type": "cloned"})
    except:
        pass
    return voices


def voiceClone(audio_path: str, voice_name: str = "", text: str = "", language: str = "zh"):
    """
    上传音频克隆声音 → 返回 voice_id
    MiniMax 克隆需要: file_id → 用 file_id 调用 voice_clone API → 得到 voice_id
    """
    api_key = _get_api_key()
    if not api_key:
        raise ValueError("请先设置 MiniMax API Key（在设置页面填写）")

    # Step 1: 上传音频文件获取 file_id
    upload_url = f"{API_BASE}/v1/files/upload"
    with open(audio_path, "rb") as f:
        files = {"file": (os.path.basename(audio_path), f, "audio/mpeg")}
        resp = requests.post(upload_url, headers={"Authorization": f"Bearer {api_key}"}, files=files)
        resp.raise_for_status()
        file_id = resp.json()["file"]["file_id"]

    # Step 2: 克隆声音
    clone_url = f"{API_BASE}/v1/voice_clone"
    body = {
        "file_id": file_id,
        "voice_id": f"clone_{voice_name}_{int(time.time())}",
        "text": text or "这是一个测试音频用于声音克隆",
        "language": language,
        "model": "speech-02-hd"
    }
    gid = _get_group_id()
    if gid: body["group_id"] = gid

    resp = requests.post(clone_url, headers={
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }, json=body)
    resp.raise_for_status()
    result = resp.json()

    return {
        "voice_id": result.get("voice_id", ""),
        "file_id": file_id,
        "status": result.get("status", "success")
    }


def soundClone(
    mode: str = "preset",
    text: str = "",
    prompt_text: str = "",
    prompt_audio_path: str = "",
    output_path: str = "",
    speed: float = 1.0,
    seed: int = 42,
    voice_id: str = "male-qn-qingse",
    model: str = "speech-02-hd",
    emotion: str = "",
    volume: float = 1.0,
    pitch: int = 0,
    sample_rate: int = 32000,
    bitrate: int = 128000
):
    """
    MiniMax TTS 语音合成

    支持两种模式:
    1. preset: 使用 MiniMax 预设声音（如 male-qn-qingse）
    2. clone: 先用 voiceClone() 克隆声音，再用返回的 voice_id 合成

    :param voice_id: 声音 ID（预设或克隆后的 ID）
    :param model: speech-02-hd / speech-02-turbo / speech-01-hd / speech-01-turbo
    :param emotion: happy/sad/angry/fearful/disgusted/surprised/neutral
    :param volume: 音量 0.1-10.0
    :param pitch: 音高 -12 到 12
    """
    if not text:
        raise ValueError("text 不能为空")

    api_key = _get_api_key()
    if not api_key:
        raise ValueError("请先设置 MiniMax API Key")

    if not output_path:
        output_path = os.path.join(os.path.dirname(prompt_audio_path or '/tmp'), f"tts_{seed}.mp3")
    os.makedirs(os.path.dirname(output_path) or '.', exist_ok=True)

    url = f"{API_BASE}/v1/t2a_v2"
    if not TTS_GROUP_ID:
        gid = _get_group_id()
    else:
        gid = TTS_GROUP_ID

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
            "channel": 1
        }
    }

    if emotion:
        body["voice_setting"]["emotion"] = emotion

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    resp = requests.post(url, headers=headers, json=body, timeout=60)
    resp.raise_for_status()
    result = resp.json()

    if result.get("base_resp", {}).get("status_code") != 0:
        raise RuntimeError(f"MiniMax API 错误: {result.get('base_resp', {}).get('status_msg', 'unknown')}")

    # 获取音频数据（MiniMax 返回 hex 编码的音频）
    audio_hex = result.get("data", {}).get("audio", "")
    if audio_hex:
        audio_bytes = bytes.fromhex(audio_hex)
        with open(output_path, "wb") as f:
            f.write(audio_bytes)
    else:
        raise RuntimeError(f"响应中无音频数据: {list(result.get('data', {}).keys())}")

    # 获取时长（优先 mutagen，其次 ffprobe）
    duration = 0
    if output_path.endswith('.mp3'):
        try:
            from mutagen.mp3 import MP3
            duration = MP3(output_path).info.length
        except:
            pass
    if duration == 0:
        try:
            import subprocess, json
            probe = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json",
                "-show_format", output_path], capture_output=True, text=True)
            duration = float(json.loads(probe.stdout)["format"]["duration"])
        except:
            pass

    # 字幕（如果 MiniMax 返回了）
    subtitles = []
    if result.get("data", {}).get("subtitle"):
        subtitles = result["data"]["subtitle"]

    return {
        "output_path": output_path,
        "duration": duration,
        "subtitles": subtitles,
        "voice_id": voice_id,
        "model": model
    }
