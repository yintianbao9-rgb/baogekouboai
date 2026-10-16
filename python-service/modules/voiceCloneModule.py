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
import uuid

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


def _ensure_api_voice_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS voice_api_plugin (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            endpoint TEXT NOT NULL,
            api_key TEXT DEFAULT '',
            provider TEXT DEFAULT 'custom',
            remote_voice_id TEXT NOT NULL,
            headers TEXT DEFAULT '{}',
            request_template TEXT DEFAULT '',
            response_mode TEXT DEFAULT 'auto',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()


def _get_api_voice(voice_id: str):
    if not voice_id:
        return None
    try:
        conn = _get_db()
        _ensure_api_voice_table(conn)
        row = conn.execute("""
            SELECT id, name, endpoint, api_key, provider, remote_voice_id, headers, request_template, response_mode
            FROM voice_api_plugin WHERE id=?
        """, (voice_id,)).fetchone()
        conn.close()
        if not row:
            return None
        return {
            "id": row[0],
            "name": row[1],
            "endpoint": row[2],
            "api_key": row[3] or "",
            "provider": row[4] or "custom",
            "remote_voice_id": row[5],
            "headers": json.loads(row[6] or "{}"),
            "request_template": row[7] or "",
            "response_mode": row[8] or "auto",
        }
    except Exception as e:
        logger.warning(f"[voiceApi] 读取 API 音色失败: {e}")
        return None


def registerApiVoice(
    name: str,
    endpoint: str,
    remote_voice_id: str,
    api_key: str = "",
    provider: str = "custom",
    headers: dict = None,
    request_template: str = "",
    response_mode: str = "auto",
    voice_id: str = "",
):
    """
    注册外部 TTS API 音色。

    默认请求体:
      {"text": "...", "voice_id": "...", "speed": 1.0, "volume": 1.0, "emotion": "", "format": "mp3"}

    响应支持:
      1. 直接返回 audio/mpeg 等音频二进制
      2. JSON: {"audio_url": "..."}
      3. JSON: {"audio_base64": "..."}
      4. JSON: {"audio_hex": "..."} 或 {"data": {"audio": "..."}}
    """
    if not name:
        raise ValueError("name 不能为空")
    if not endpoint:
        raise ValueError("endpoint 不能为空")
    if not remote_voice_id:
        raise ValueError("remote_voice_id 不能为空")
    if not voice_id:
        voice_id = f"api_{provider}_{uuid.uuid4().hex[:12]}"

    conn = _get_db()
    _ensure_api_voice_table(conn)
    conn.execute("""
        INSERT OR REPLACE INTO voice_api_plugin
        (id, name, endpoint, api_key, provider, remote_voice_id, headers, request_template, response_mode, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
    """, (
        voice_id,
        name,
        endpoint,
        api_key or "",
        provider or "custom",
        remote_voice_id,
        json.dumps(headers or {}, ensure_ascii=False),
        request_template or "",
        response_mode or "auto",
    ))
    conn.commit()
    conn.close()
    return {"voice_id": voice_id, "name": name, "provider": provider or "custom"}


def registerMiniMaxApiVoice(
    name: str,
    api_key: str,
    remote_voice_id: str,
    group_id: str = "",
    model: str = "speech-02-turbo",
    endpoint: str = "",
    voice_id: str = "",
):
    """注册 MiniMax 外部音色。用户只需要填 API Key + MiniMax voice_id。"""
    if not name:
        raise ValueError("name 不能为空")
    if not api_key:
        raise ValueError("MiniMax API Key 不能为空")
    if not remote_voice_id:
        raise ValueError("MiniMax voice_id 不能为空")

    group_line = f',\n  "group_id": {json.dumps(group_id, ensure_ascii=False)}' if group_id else ""
    request_template = f"""{{
  "model": {json.dumps(model or "speech-02-turbo", ensure_ascii=False)},
  "text": "{{{{text}}}}",
  "stream": false,
  "voice_setting": {{
    "voice_id": "{{{{voice_id}}}}",
    "speed": {{{{speed}}}},
    "vol": {{{{volume}}}},
    "pitch": 0
  }},
  "audio_setting": {{
    "sample_rate": {{{{sample_rate}}}},
    "bitrate": {{{{bitrate}}}},
    "format": "mp3",
    "channel": 1
  }}{group_line}
}}"""

    return registerApiVoice(
        name=name,
        endpoint=endpoint or f"{API_BASE}/v1/t2a_v2",
        api_key=api_key,
        provider="minimax",
        remote_voice_id=remote_voice_id,
        request_template=request_template,
        response_mode="auto",
        voice_id=voice_id,
    )


def listApiVoices():
    try:
        conn = _get_db()
        _ensure_api_voice_table(conn)
        rows = conn.execute("""
            SELECT id, name, provider, remote_voice_id, endpoint, updated_at
            FROM voice_api_plugin ORDER BY updated_at DESC
        """).fetchall()
        conn.close()
        return [
            {
                "id": row[0],
                "name": row[1],
                "type": "api",
                "provider": row[2],
                "remote_voice_id": row[3],
                "endpoint": row[4],
                "updated_at": row[5],
            }
            for row in rows
        ]
    except Exception as e:
        logger.warning(f"[voiceApi] listApiVoices 失败: {e}")
        return []


def _render_api_payload(plugin, text, speed, volume, emotion, sample_rate, bitrate):
    context = {
        "text": text,
        "voice_id": plugin["remote_voice_id"],
        "speed": speed,
        "volume": volume,
        "emotion": emotion,
        "sample_rate": sample_rate,
        "bitrate": bitrate,
        "format": "mp3",
    }
    template = plugin.get("request_template") or ""
    if template.strip():
        rendered = template
        for key, value in context.items():
            rendered = rendered.replace("{{" + key + "}}", str(value if value is not None else ""))
        return json.loads(rendered)
    return context


def _write_api_audio_response(resp, output_path):
    content_type = (resp.headers.get("Content-Type") or "").lower()
    if "audio/" in content_type or "application/octet-stream" in content_type:
        with open(output_path, "wb") as f:
            f.write(resp.content)
        return

    data = resp.json()
    audio_url = data.get("audio_url") or data.get("url") or data.get("data", {}).get("audio_url")
    if audio_url:
        audio_resp = requests.get(audio_url, timeout=120)
        audio_resp.raise_for_status()
        with open(output_path, "wb") as f:
            f.write(audio_resp.content)
        return

    audio_base64 = data.get("audio_base64") or data.get("base64") or data.get("data", {}).get("audio_base64")
    if audio_base64:
        with open(output_path, "wb") as f:
            f.write(base64.b64decode(audio_base64))
        return

    audio_hex = data.get("audio_hex") or data.get("audio") or data.get("data", {}).get("audio")
    if audio_hex:
        with open(output_path, "wb") as f:
            f.write(bytes.fromhex(audio_hex))
        return

    base_resp = data.get("base_resp") or {}
    status_msg = base_resp.get("status_msg") or base_resp.get("message") or ""
    raise RuntimeError(
        f"API 响应里没有可识别音频字段: {list(data.keys())} {status_msg}".strip()
    )


def _soundCloneApiVoice(
    plugin,
    text,
    output_path,
    speed,
    volume,
    emotion,
    sample_rate,
    bitrate,
):
    if not output_path:
        output_path = os.path.join("/tmp", f"tts_api_{int(time.time())}.mp3")
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    headers = {
        "Content-Type": "application/json",
        **(plugin.get("headers") or {}),
    }
    if plugin.get("api_key") and "Authorization" not in headers:
        headers["Authorization"] = f"Bearer {plugin['api_key']}"

    if plugin.get("provider") == "minimax":
        payload = {
            "model": "speech-02-turbo",
            "text": text,
            "stream": False,
            "voice_setting": {
                "voice_id": plugin["remote_voice_id"],
                "speed": speed,
                "vol": volume,
                "pitch": 0,
            },
            "audio_setting": {
                "sample_rate": sample_rate,
                "bitrate": bitrate,
                "format": "mp3",
                "channel": 1,
            },
        }
        try:
            template = json.loads(plugin.get("request_template") or "{}")
            if template.get("model"):
                payload["model"] = template["model"]
            if template.get("group_id"):
                payload["group_id"] = template["group_id"]
        except Exception:
            pass
    else:
        payload = _render_api_payload(plugin, text, speed, volume, emotion, sample_rate, bitrate)
    logger.info(f"[voiceApi] provider={plugin['provider']} voice={plugin['id']} endpoint={plugin['endpoint']}")
    last_error = None
    for attempt in range(3):
        try:
            resp = requests.post(plugin["endpoint"], headers=headers, json=payload, timeout=180)
            resp.raise_for_status()
            _write_api_audio_response(resp, output_path)
            last_error = None
            break
        except Exception as e:
            last_error = e
            logger.warning(f"[voiceApi] 第 {attempt + 1}/3 次合成失败: {e}")
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
    if last_error:
        raise last_error

    return {
        "output_path": output_path,
        "duration": _get_duration(output_path),
        "subtitles": [],
        "voice_id": plugin["id"],
        "provider": plugin["provider"],
        "remote_voice_id": plugin["remote_voice_id"],
        "model": "api-plugin",
        "used_fallback": False,
    }


def _soundCloneOpenVoice(voice_id, text, output_path, speed, emotion):
    """将开放协议音色接入既有 soundClone 调用面。"""
    parts = str(voice_id).split(":", 2)
    if len(parts) < 2 or not parts[1]:
        raise ValueError("开放音色 ID 格式错误")
    from openProviderModule import synthesize
    result = synthesize(
        profile_id=parts[1],
        voice_id=parts[2] if len(parts) > 2 else "",
        text=text,
        output_path=output_path,
        speed=speed,
        emotion=emotion or "",
    )
    result.update({"duration": _get_duration(output_path), "model": "open-provider"})
    return result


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
    voices.extend(listApiVoices())
    try:
        from openProviderModule import list_voice_entries
        voices.extend(list_voice_entries())
    except Exception as e:
        logger.warning(f"[voiceClone] 读取开放音色失败: {e}")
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
    enable_fallback: bool = True,
    fallback_voice_id: str = "male-qn-qingse",
):
    """
    MiniMax TTS 语音合成

    参数:
        voice_id: 预设音色 ID 或克隆后的 voice_id
        model: speech-02-hd（高清）/ speech-02-turbo（快速）
        emotion: happy / sad / angry / fearful / disgusted / surprised / neutral
        enable_fallback: 失败时是否自动切到 fallback_voice_id 重试(第十章第11节)
    """
    if not text:
        raise ValueError("text 不能为空")

    if str(voice_id).startswith("open_voice:"):
        return _soundCloneOpenVoice(voice_id, text, output_path, speed, emotion)

    api_plugin = _get_api_voice(voice_id)
    if api_plugin:
        return _soundCloneApiVoice(
            api_plugin,
            text,
            output_path,
            speed,
            volume,
            emotion,
            sample_rate,
            bitrate,
        )

    api_key, group_id = _get_config()
    if not api_key:
        raise ValueError("请先设置 MiniMax API Key（在设置页面填写）")

    if not output_path:
        out_dir = os.path.dirname(prompt_audio_path) or "/tmp"
        output_path = os.path.join(out_dir, f"tts_{int(time.time())}.mp3")
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    def _tts_once(vid: str, mdl: str, emo: str) -> dict:
        body = {
            "model": mdl,
            "text": text,
            "stream": False,
            "voice_setting": {
                "voice_id": vid,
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
        if emo:
            body["voice_setting"]["emotion"] = emo
        if group_id:
            body["group_id"] = group_id

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        logger.info(f"[soundClone] voice={vid} model={mdl} speed={speed}")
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
            err_msg = result.get("base_resp", {}).get("status_msg", "unknown")
            raise RuntimeError(f"MiniMax API 错误: {err_msg}")

        audio_hex = result.get("data", {}).get("audio", "")
        if not audio_hex:
            raise RuntimeError(
                f"响应中无音频数据,keys={list(result.get('data', {}).keys())}"
            )

        return {
            "audio_hex": audio_hex,
            "subtitles": result.get("data", {}).get("subtitle", []),
        }

    # ─── 主调用 + 兜底(第十章第11节) ─────────────
    final_voice = voice_id
    final_model = model
    used_fallback = False
    fallback_chain = [
        (voice_id, model),                  # 第一次:用户指定
        (fallback_voice_id, "speech-02-turbo"),  # 第二次:降级音色 + 快速模型
    ]

    for i, (vid, mdl) in enumerate(fallback_chain):
        try:
            r = _tts_once(vid, mdl, emotion)
            audio_bytes = bytes.fromhex(r["audio_hex"])
            with open(output_path, "wb") as f:
                f.write(audio_bytes)
            final_voice = vid
            final_model = mdl
            if i > 0:
                used_fallback = True
                logger.warning(
                    f"[soundClone] ⚠️  主音色 {voice_id} 失败,已降级到 {vid}+{mdl}"
                )
            break
        except Exception as e:
            logger.warning(f"[soundClone] 第 {i+1} 次尝试失败: {e}")
            if i == len(fallback_chain) - 1:
                # 最后一次也失败,抛出
                raise
            continue
    else:
        # 不可达
        raise RuntimeError("TTS 兜底链异常")

    # 读取时长
    duration = _get_duration(output_path)
    subtitles = r["subtitles"]
    logger.info(
        f"[soundClone] 完成: {output_path} ({duration:.1f}s) "
        f"voice={final_voice} fallback={used_fallback}"
    )

    return {
        "output_path": output_path,
        "duration": duration,
        "subtitles": subtitles,
        "voice_id": final_voice,
        "model": final_model,
        "used_fallback": used_fallback,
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
