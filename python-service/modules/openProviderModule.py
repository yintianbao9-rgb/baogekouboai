"""开放文案 / 声音 / 数字人服务连接器。

客户端不依赖 HeyGen、HeyGem 或任何具体推理框架。模型所在机器只要实现
docs/open-provider-protocol.md 定义的 HTTP 协议，就能被本机工作流调用。
"""
from __future__ import annotations

import base64
import json
import os
import sqlite3
import time
import uuid
from pathlib import Path
from urllib.parse import urljoin

import requests

_DEFAULT_APP_DATA = os.path.expanduser("~/Library/Application Support/qingyu-clone")
APP_DATA_DIR = os.environ.get("QINGYU_APP_DATA_DIR", _DEFAULT_APP_DATA)
PROVIDER_DB = os.environ.get("QINGYU_PROVIDER_DB", os.path.join(APP_DATA_DIR, "provider_accounts.db"))


def reset_db_path():
    global APP_DATA_DIR, PROVIDER_DB
    APP_DATA_DIR = os.environ.get("QINGYU_APP_DATA_DIR", _DEFAULT_APP_DATA)
    PROVIDER_DB = os.environ.get("QINGYU_PROVIDER_DB", os.path.join(APP_DATA_DIR, "provider_accounts.db"))


def _db():
    os.makedirs(os.path.dirname(PROVIDER_DB), exist_ok=True)
    conn = sqlite3.connect(PROVIDER_DB)
    conn.row_factory = sqlite3.Row
    return conn


def _init():
    conn = _db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS open_provider_profiles (
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL,
            base_url TEXT NOT NULL, api_key TEXT DEFAULT '', model_id TEXT DEFAULT '',
            avatar_id TEXT DEFAULT '', aspect_ratio TEXT DEFAULT '9:16',
            enabled INTEGER DEFAULT 1, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()


_init()


def _mask(value: str) -> str:
    return "" if not value else ("****" if len(value) < 9 else f"{value[:3]}****{value[-4:]}")


def _base_url(value: str) -> str:
    value = (value or "").strip().rstrip("/")
    if not value.startswith(("http://", "https://")):
        raise ValueError("API 地址必须以 http:// 或 https:// 开头")
    return value


def _headers(profile: dict) -> dict:
    headers = {"Accept": "application/json"}
    if profile.get("api_key"):
        headers["Authorization"] = f"Bearer {profile['api_key']}"
    return headers


def _as_public(profile: dict) -> dict:
    return {**profile, "api_key": "", "api_key_masked": _mask(profile.get("api_key", ""))}


def _row(row) -> dict:
    return dict(row) if row else {}


def save_profile(kind: str, name: str, base_url: str, api_key: str = "", model_id: str = "", avatar_id: str = "", aspect_ratio: str = "9:16", profile_id: str = "") -> dict:
    if kind not in {"llm", "voice", "avatar"}:
        raise ValueError("kind 只能是 llm、voice 或 avatar")
    if not name.strip():
        raise ValueError("请填写连接名称")
    if kind == "avatar" and not avatar_id.strip():
        raise ValueError("开放数字人需要填写 avatar_id")
    profile_id = profile_id or f"open_{kind}_{uuid.uuid4().hex[:12]}"
    conn = _db()
    conn.execute("""
        INSERT INTO open_provider_profiles (id, kind, name, base_url, api_key, model_id, avatar_id, aspect_ratio, enabled, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, datetime('now'))
        ON CONFLICT(id) DO UPDATE SET name=excluded.name, base_url=excluded.base_url,
          api_key=excluded.api_key, model_id=excluded.model_id, avatar_id=excluded.avatar_id,
          aspect_ratio=excluded.aspect_ratio, enabled=1, updated_at=datetime('now')
    """, (profile_id, kind, name.strip(), _base_url(base_url), api_key or "", model_id or "", avatar_id or "", aspect_ratio or "9:16"))
    conn.commit()
    row = conn.execute("SELECT * FROM open_provider_profiles WHERE id=?", (profile_id,)).fetchone()
    conn.close()
    return _as_public(_row(row))


def list_profiles(kind: str = "") -> dict:
    conn = _db()
    if kind:
        rows = conn.execute("SELECT * FROM open_provider_profiles WHERE kind=? AND enabled=1 ORDER BY updated_at DESC", (kind,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM open_provider_profiles WHERE enabled=1 ORDER BY updated_at DESC").fetchall()
    conn.close()
    return {"profiles": [_as_public(_row(row)) for row in rows]}


def delete_profile(profile_id: str) -> dict:
    conn = _db()
    cur = conn.execute("DELETE FROM open_provider_profiles WHERE id=?", (profile_id,))
    conn.commit()
    conn.close()
    return {"deleted": cur.rowcount}


def _get(profile_id: str, kind: str = "") -> dict:
    conn = _db()
    row = conn.execute("SELECT * FROM open_provider_profiles WHERE id=? AND enabled=1", (profile_id,)).fetchone()
    conn.close()
    profile = _row(row)
    if not profile or (kind and profile["kind"] != kind):
        raise ValueError("开放接口连接不存在或已停用")
    return profile


def test_connection(profile_id: str) -> dict:
    profile = _get(profile_id)
    try:
        if profile["kind"] == "llm":
            generate_text(profile_id, "只输出 OK", max_tokens=8)
            return {"success": True, "message": "文案接口调用正常"}
        resp = requests.get(urljoin(profile["base_url"] + "/", "health"), headers=_headers(profile), timeout=10)
        if not resp.ok:
            return {"success": False, "error": f"健康检查 HTTP {resp.status_code}"}
        return {"success": True, "message": "连接正常"}
    except requests.RequestException as exc:
        return {"success": False, "error": f"无法连接 API：{exc}"}


def _content_to_text(content) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        return "".join(
            item.get("text", "") if isinstance(item, dict) else str(item)
            for item in content
        ).strip()
    return ""


def _extract_text(payload: dict) -> str:
    choices = payload.get("choices") or []
    if choices:
        choice = choices[0] if isinstance(choices[0], dict) else {}
        message = choice.get("message") or {}
        text = _content_to_text(message.get("content")) or _content_to_text(choice.get("text"))
        if text:
            return text
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    return _content_to_text(
        payload.get("output_text") or payload.get("text") or data.get("output_text") or data.get("text")
    )


def generate_text(profile_id: str, prompt: str, system: str = "", temperature: float = 0.7, max_tokens: int = 1200) -> dict:
    """调用一个 OpenAI 兼容的文案 API。

    LLM profile 的 API 地址填写完整 chat/completions 地址，例如：
    http://192.168.1.20:8000/v1/chat/completions。
    """
    profile = _get(profile_id, "llm")
    if not str(prompt or "").strip():
        raise ValueError("文案提示词不能为空")
    messages = []
    if system.strip():
        messages.append({"role": "system", "content": system.strip()})
    messages.append({"role": "user", "content": prompt.strip()})
    payload = {
        "model": profile.get("model_id") or "default",
        "messages": messages,
        "temperature": max(0, min(float(temperature), 2)),
        "max_tokens": max(1, min(int(max_tokens), 4096)),
        "stream": False,
    }
    response = requests.post(
        profile["base_url"],
        headers={**_headers(profile), "Content-Type": "application/json"},
        json=payload,
        timeout=180,
    )
    response.raise_for_status()
    try:
        data = response.json()
    except ValueError as exc:
        raise RuntimeError("文案接口没有返回 JSON") from exc
    text = _extract_text(data if isinstance(data, dict) else {})
    if not text:
        raise RuntimeError("文案接口响应中没有可用文本")
    return {"success": True, "text": text, "provider": "open", "model": payload["model"]}


def _write_media_response(response, output_path: str, url_key: str) -> None:
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    content_type = (response.headers.get("content-type") or "").lower()
    if "audio/" in content_type or "video/" in content_type or "application/octet-stream" in content_type:
        Path(output_path).write_bytes(response.content)
        return
    payload = response.json()
    nested = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    media_url = payload.get(url_key) or nested.get(url_key)
    if media_url:
        media = requests.get(media_url, headers=_headers({}), timeout=300)
        media.raise_for_status()
        Path(output_path).write_bytes(media.content)
        return
    encoded = payload.get("audio_base64") or nested.get("audio_base64")
    if encoded:
        Path(output_path).write_bytes(base64.b64decode(encoded))
        return
    raise RuntimeError(f"服务响应没有 {url_key} 或媒体二进制")


def list_voice_entries() -> list[dict]:
    return [{"id": f"open_voice:{p['id']}", "name": p["name"], "type": "open_api", "provider": "open", "remote_voice_id": p.get("model_id", "")}
            for p in list_profiles("voice")["profiles"]]


def clone_voice(profile_id: str, audio_path: str, voice_name: str, language: str = "zh") -> dict:
    profile = _get(profile_id, "voice")
    if not os.path.isfile(audio_path):
        raise ValueError("参考音频文件不存在")
    with open(audio_path, "rb") as stream:
        resp = requests.post(urljoin(profile["base_url"] + "/", "v1/voices"), headers=_headers(profile),
                             data={"name": voice_name, "language": language},
                             files={"reference_audio": (os.path.basename(audio_path), stream)}, timeout=300)
    resp.raise_for_status()
    payload = resp.json()
    voice_id = payload.get("voice_id") or payload.get("data", {}).get("voice_id")
    if not voice_id:
        raise RuntimeError("克隆服务没有返回 voice_id")
    conn = _db()
    conn.execute("UPDATE open_provider_profiles SET model_id=?, updated_at=datetime('now') WHERE id=?", (str(voice_id), profile_id))
    conn.commit()
    conn.close()
    return {"success": True, "voice_id": f"open_voice:{profile_id}:{voice_id}", "remote_voice_id": voice_id, "name": voice_name}


def synthesize(profile_id: str, voice_id: str, text: str, output_path: str, speed: float = 1.0, emotion: str = "") -> dict:
    profile = _get(profile_id, "voice")
    remote_voice_id = voice_id or profile.get("model_id", "")
    if not remote_voice_id:
        raise ValueError("请填写 voice_id，或先克隆声音")
    response = requests.post(urljoin(profile["base_url"] + "/", "v1/tts"), headers={**_headers(profile), "Content-Type": "application/json"},
                             json={"text": text, "voice_id": remote_voice_id, "speed": speed, "emotion": emotion or "", "format": "mp3"}, timeout=300)
    response.raise_for_status()
    _write_media_response(response, output_path, "audio_url")
    return {"success": True, "output_path": output_path, "voice_id": remote_voice_id, "provider": "open"}


def generate_digital_human_job(profile_id: str, audio_file: str, output_dir: str, title: str = "", aspect_ratio: str = "") -> dict:
    profile = _get(profile_id, "avatar")
    if not os.path.isfile(audio_file):
        raise ValueError("开放数字人必须使用第 3 步生成的音频")
    with open(audio_file, "rb") as stream:
        response = requests.post(urljoin(profile["base_url"] + "/", "v1/avatar/jobs"), headers=_headers(profile),
            data={"avatar_id": profile["avatar_id"], "aspect_ratio": aspect_ratio or profile["aspect_ratio"], "title": title or profile["name"]},
            files={"audio_file": (os.path.basename(audio_file), stream)}, timeout=300)
    response.raise_for_status()
    payload = response.json()
    job_id = payload.get("job_id") or payload.get("data", {}).get("job_id")
    if not job_id:
        raise RuntimeError("数字人服务没有返回 job_id")
    deadline = time.time() + 1800
    while time.time() < deadline:
        status = requests.get(urljoin(profile["base_url"] + "/", f"v1/avatar/jobs/{job_id}"), headers=_headers(profile), timeout=60)
        status.raise_for_status()
        result = status.json().get("data") or status.json()
        state = str(result.get("status", "")).lower()
        if state == "succeeded":
            output_path = os.path.join(output_dir or APP_DATA_DIR, f"open_avatar_{int(time.time())}.mp4")
            _write_media_response(type("Response", (), {"headers": {"content-type": "application/json"}, "json": lambda _: result})(), output_path, "video_url")
            return {"success": True, "provider": "open", "provider_job_id": job_id, "output_file": output_path}
        if state in {"failed", "cancelled"}:
            raise RuntimeError(result.get("error") or "开放数字人任务失败")
        time.sleep(2)
    raise TimeoutError("开放数字人任务超过 30 分钟未完成")
