"""
HeyGen Provider — 商业主线数字人。

这是宝哥智能体的推荐数字人引擎。BYOK（Bring Your Own Key）：
用户自己填写 HeyGen API Key，平台不垫付。本模块负责：

  1. 保存/读取用户的 HeyGen API Key 与 Avatar/Voice 配置（本地 sqlite）
  2. 拉取 HeyGen 上的 avatar / voice 列表（供用户在 UI 选取）
  3. 提交 / 轮询 / 下载 视频生成任务
  4. 暴露 generate_digital_human_job 包装器供 apiQueueModule 调用

注意：
  - API Key 不能写入 provider_usage_logs（仅写 masked key）
  - 前端展示时只能返回 masked key，例如 "sk-****abcd"
  - 数字人必须由第 3 步实际生成的音频驱动；不得回退为文本 TTS
  - HeyGen 失败不静默切换其他引擎，让用户处理 Key / Avatar / Voice / 余额
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import subprocess
import time
import uuid
from typing import Any
from urllib import error as urlerr
from urllib import parse, request

logger = logging.getLogger("heygenProviderModule")

# ── HeyGen API 端点 ───────────────────────────────────────────
HEYGEN_API_BASE = "https://api.heygen.com"
HEYGEN_VERSION = "v3"

# ── 本地存储 ───────────────────────────────────────────
_DEFAULT_APP_DATA = os.path.expanduser(
    "~/Library/Application Support/qingyu-clone"
)
APP_DATA_DIR = os.environ.get("QINGYU_APP_DATA_DIR", _DEFAULT_APP_DATA)
PROVIDER_DB = os.environ.get(
    "QINGYU_PROVIDER_DB",
    os.path.join(APP_DATA_DIR, "provider_accounts.db"),
)
os.makedirs(os.path.dirname(PROVIDER_DB), exist_ok=True)


def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(PROVIDER_DB)
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.row_factory = sqlite3.Row
    return conn


# 测试可调用：清掉路径缓存，重新读环境变量
def reset_db_path():
    global PROVIDER_DB, APP_DATA_DIR
    APP_DATA_DIR = os.environ.get("QINGYU_APP_DATA_DIR", _DEFAULT_APP_DATA)
    PROVIDER_DB = os.environ.get(
        "QINGYU_PROVIDER_DB",
        os.path.join(APP_DATA_DIR, "provider_accounts.db"),
    )


def _init() -> None:
    conn = _db()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS provider_accounts (
            id TEXT PRIMARY KEY,
            user_id TEXT DEFAULT '',
            provider TEXT NOT NULL,
            account_name TEXT,
            api_key TEXT NOT NULL,
            status TEXT DEFAULT 'active',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS heygen_avatar_profiles (
            id TEXT PRIMARY KEY,
            user_id TEXT DEFAULT '',
            name TEXT NOT NULL,
            avatar_id TEXT NOT NULL,
            voice_id TEXT DEFAULT '',
            aspect_ratio TEXT DEFAULT '9:16',
            preview_url TEXT DEFAULT '',
            metadata_json TEXT DEFAULT '{}',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS provider_usage_logs (
            id TEXT PRIMARY KEY,
            user_id TEXT DEFAULT '',
            provider TEXT NOT NULL,
            provider_job_id TEXT,
            local_job_id TEXT,
            status TEXT,
            estimated_seconds REAL DEFAULT 0,
            estimated_cost_usd REAL DEFAULT 0,
            request_json TEXT DEFAULT '{}',
            response_json TEXT DEFAULT '{}',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE INDEX IF NOT EXISTS idx_provider_accounts_user
            ON provider_accounts(user_id, provider);
        CREATE INDEX IF NOT EXISTS idx_heygen_profiles_user
            ON heygen_avatar_profiles(user_id);
        CREATE INDEX IF NOT EXISTS idx_provider_logs_user
            ON provider_usage_logs(user_id, provider);
        """
    )
    conn.commit()
    conn.close()


_init()


# ── Key mask 工具 ────────────────────────────────────────
def _mask_key(api_key: str) -> str:
    """对 API Key 做 masked 输出，永远不返回明文。"""
    if not api_key:
        return ""
    if len(api_key) <= 8:
        return "****"
    return f"{api_key[:3]}****{api_key[-4:]}"


def _heygen_cli() -> str | None:
    """Locate the official HeyGen CLI installed for the current macOS user."""
    candidates = [
        os.environ.get("HEYGEN_CLI_PATH", ""),
        shutil.which("heygen") or "",
        os.path.expanduser("~/.local/bin/heygen"),
    ]
    return next((path for path in candidates if path and os.path.isfile(path) and os.access(path, os.X_OK)), None)


def _cli_json(args: list[str], timeout: int = 30) -> dict:
    """Run the official CLI without exposing credentials in logs or arguments."""
    cli = _heygen_cli()
    if not cli:
        raise RuntimeError("未安装 HeyGen CLI，请先执行 heygen auth login --oauth")
    try:
        result = subprocess.run(
            [cli, *args], text=True, capture_output=True, timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired as e:
        raise RuntimeError("HeyGen 请求超时") from e

    raw = (result.stdout or "").strip()
    try:
        payload = json.loads(raw or "{}")
    except json.JSONDecodeError:
        payload = {}
    if result.returncode != 0 or payload.get("error"):
        error_data = payload.get("error") if isinstance(payload.get("error"), dict) else {}
        detail = error_data.get("message") or (result.stderr or raw) or "未知错误"
        raise RuntimeError(f"HeyGen CLI: {detail.strip()[:500]}")
    return payload


def _cli_connection() -> dict | None:
    """Return CLI account metadata when OAuth/API-key credentials are actually valid."""
    if not _heygen_cli():
        return None
    try:
        return _cli_json(["auth", "status"], timeout=15)
    except RuntimeError:
        return None


def _cli_upload_audio_asset(audio_file: str) -> str:
    """Upload the locally generated narration through the official HeyGen CLI."""
    if not audio_file or not os.path.isfile(audio_file):
        raise RuntimeError("第 3 步生成的音频文件不存在，请重新生成声音")
    if os.path.getsize(audio_file) > 32 * 1024 * 1024:
        raise RuntimeError("第 3 步音频超过 HeyGen 32MB 上传限制，请缩短文案或压缩音频")
    payload = _cli_json(["asset", "create", "--file", audio_file], timeout=180)
    asset_id = _nested_value(payload, "asset_id", "id")
    if not asset_id:
        raise RuntimeError("HeyGen 音频上传完成但未返回 asset_id")
    return str(asset_id)


def _nested_value(payload: dict, *keys: str) -> Any:
    """Find common CLI response fields without coupling the UI to one envelope shape."""
    pending: list[Any] = [payload]
    while pending:
        node = pending.pop(0)
        if isinstance(node, dict):
            for key in keys:
                if node.get(key) not in (None, ""):
                    return node[key]
            pending.extend(v for v in node.values() if isinstance(v, (dict, list)))
        elif isinstance(node, list):
            pending.extend(node)
    return ""


def _cli_avatars() -> dict:
    # A group is only an identity container. Video creation requires a ready
    # look id, so list looks directly instead of exposing unusable group ids.
    payload = _cli_json(["avatar", "looks", "list", "--ownership", "private", "--limit", "50"], timeout=30)
    looks = _nested_value(payload, "looks", "avatar_looks", "items", "data")
    if isinstance(looks, dict):
        looks = _nested_value(looks, "looks", "avatar_looks", "items")
    avatars = []
    for look in looks if isinstance(looks, list) else []:
        avatar_id = look.get("id") or look.get("avatar_id") or look.get("look_id") or ""
        if not avatar_id or look.get("status") not in (None, "completed", "ready"):
            continue
        avatars.append({
            "avatar_id": avatar_id,
            "name": look.get("name") or avatar_id,
            "preview_url": look.get("preview_image_url") or look.get("preview_url") or "",
            "gender": look.get("gender") or "",
            "default_voice_id": look.get("default_voice_id") or "",
            "type": "user",
        })
    return {"success": True, "avatars": avatars, "count": len(avatars), "connection_mode": "oauth"}


def _cli_voices() -> dict:
    payload = _cli_json(["voice", "list", "--type", "private", "--limit", "100"], timeout=30)
    voices_raw = _nested_value(payload, "voices", "items", "data")
    if isinstance(voices_raw, dict):
        voices_raw = _nested_value(voices_raw, "voices", "items")
    voices = [
        {
            "voice_id": voice.get("voice_id") or voice.get("id") or "",
            "name": voice.get("name") or voice.get("display_name") or "",
            "language": voice.get("language") or voice.get("locale") or "",
            "gender": voice.get("gender") or "",
            "preview_url": voice.get("preview_audio_url") or voice.get("preview_audio") or voice.get("preview_url") or "",
            "type": "user",
        }
        for voice in (voices_raw if isinstance(voices_raw, list) else [])
        if voice.get("voice_id") or voice.get("id")
    ]
    return {"success": True, "voices": voices, "count": len(voices), "connection_mode": "oauth"}


def _http_json(
    url: str,
    api_key: str,
    body: dict | None = None,
    method: str = "GET",
    timeout: int = 30,
) -> dict:
    """HeyGen REST 调用，统一处理 JSON / 错误码 / 错误体。"""
    data = None
    headers = {
        "X-Api-Key": api_key,
        "Accept": "application/json",
    }
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = request.Request(url, data=data, headers=headers, method=method)
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            payload = resp.read().decode("utf-8")
    except urlerr.HTTPError as e:
        raw = e.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"HeyGen HTTP {e.code}: {raw[:300] or e.reason}") from e
    except urlerr.URLError as e:
        raise RuntimeError(f"HeyGen 网络错误: {e.reason}") from e

    try:
        parsed = json.loads(payload or "{}")
    except json.JSONDecodeError as e:
        raise RuntimeError(f"HeyGen 返回非 JSON: {payload[:200]}") from e

    if isinstance(parsed, dict) and parsed.get("error"):
        # HeyGen error format: { "error": { "code": "...", "message": "..." } }
        err_msg = parsed["error"].get("message") if isinstance(parsed["error"], dict) else str(parsed["error"])
        raise RuntimeError(f"HeyGen 错误: {err_msg or payload[:200]}")
    return parsed


def _resolve_api_key(user_id: str | None) -> tuple[str, str] | None:
    """取 (masked_key, real_key)。没有存过则返回 None。"""
    conn = _db()
    try:
        row = conn.execute(
            """SELECT id, account_name, api_key FROM provider_accounts
               WHERE provider='heygen' AND status='active'
                 AND (? = '' OR user_id = ?)
               ORDER BY updated_at DESC LIMIT 1""",
            (user_id or "", user_id or ""),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    return _mask_key(row["api_key"]), row["api_key"]


# ── 公开 API ────────────────────────────────────────
def get_status(user_id: str | None = None) -> dict:
    """检查 HeyGen 配置是否完整，不直接暴露 API Key。"""
    if not user_id:
        user_id = ""

    # Local-first path: browser OAuth stored by the official CLI takes priority.
    cli_status = _cli_connection()
    if cli_status is not None:
        profiles = list_avatar_profiles(user_id).get("profiles", [])
        return {
            "success": True,
            "configured": True,
            "connection_mode": "oauth",
            "api_key_masked": "网站账号已连接",
            "account_name": "HeyGen 网站账号",
            "saved_profiles": profiles,
            "message": "已连接 HeyGen 网站账号",
        }

    masked = _resolve_api_key(user_id)
    if not masked:
        return {
            "success": True,
            "configured": False,
            "api_key_masked": "",
            "account_name": "",
            "message": "尚未配置 HeyGen API Key，去数字人页填写",
        }

    masked_key, _ = masked
    conn = _db()
    try:
        row = conn.execute(
            """SELECT account_name, updated_at FROM provider_accounts
               WHERE provider='heygen' AND status='active'
                 AND (? = '' OR user_id = ?)
               ORDER BY updated_at DESC LIMIT 1""",
            (user_id, user_id),
        ).fetchone()
        profiles = conn.execute(
            """SELECT id, name, avatar_id, voice_id, aspect_ratio, preview_url
               FROM heygen_avatar_profiles
               WHERE (? = '' OR user_id = ?)
               ORDER BY updated_at DESC""",
            (user_id, user_id),
        ).fetchall()
    finally:
        conn.close()

    return {
        "success": True,
        "configured": True,
        "api_key_masked": masked_key,
        "account_name": (row["account_name"] if row else ""),
        "updated_at": (row["updated_at"] if row else ""),
        "saved_profiles": [dict(p) for p in profiles],
        "message": "已配置",
    }


def save_account(
    api_key: str,
    account_name: str = "HeyGen",
    user_id: str | None = None,
) -> dict:
    """保存用户 HeyGen API Key。Key 落到本地 sqlite，后续会做 Keychain 加密。"""
    if not api_key or not api_key.strip():
        return {"success": False, "error": "API Key 不能为空"}
    api_key = api_key.strip()
    if not user_id:
        user_id = ""

    record_id = f"acct_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"
    conn = _db()
    try:
        conn.execute(
            """INSERT INTO provider_accounts
               (id, user_id, provider, account_name, api_key, status, updated_at)
               VALUES (?, ?, 'heygen', ?, ?, 'active', CURRENT_TIMESTAMP)""",
            (record_id, user_id, account_name, api_key),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "success": True,
        "id": record_id,
        "api_key_masked": _mask_key(api_key),
        "account_name": account_name,
        "message": "HeyGen API Key 保存成功",
    }


def _account_full(user_id: str | None) -> dict:
    """取 api_key（明文） + account 信息。失败抛错。"""
    if not user_id:
        user_id = ""
    conn = _db()
    try:
        row = conn.execute(
            """SELECT id, account_name, api_key FROM provider_accounts
               WHERE provider='heygen' AND status='active'
                 AND (? = '' OR user_id = ?)
               ORDER BY updated_at DESC LIMIT 1""",
            (user_id, user_id),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        raise RuntimeError("尚未配置 HeyGen API Key，请先保存 Key")
    return dict(row)


def list_avatars(user_id: str | None = None) -> dict:
    """调用 HeyGen API 拉取 avatar 列表。"""
    if not user_id:
        user_id = ""
    if _cli_connection() is not None:
        try:
            return _cli_avatars()
        except RuntimeError as e:
            return {"success": False, "error": str(e), "avatars": []}
    try:
        acct = _account_full(user_id)
    except RuntimeError as e:
        return {"success": False, "error": str(e), "avatars": []}

    try:
        payload = _http_json(
            f"{HEYGEN_API_BASE}/{HEYGEN_VERSION}/avatars/looks",
            acct["api_key"],
            timeout=20,
        )
    except Exception as e:
        logger.warning(f"[heygen] list_avatars failed: {e}")
        return {"success": False, "error": str(e), "avatars": []}

    data = payload.get("data") or {}
    raw = (
        data.get("looks")
        or data.get("avatar_looks")
        or data.get("avatars")
        or payload.get("looks")
        or payload.get("avatars")
        or []
    )
    avatars = [
        {
            "avatar_id": a.get("id") or a.get("avatar_id") or "",
            "name": a.get("name") or a.get("avatar_name") or a.get("display_name") or "",
            "preview_url": a.get("preview_image_url") or a.get("preview_url") or a.get("thumbnail_url") or "",
            "gender": a.get("gender") or "",
            "type": a.get("avatar_type") or ("user" if a.get("is_custom") else "library"),
        }
        for a in raw
        if a.get("avatar_id") or a.get("id")
    ]
    return {"success": True, "avatars": avatars, "count": len(avatars)}


def list_voices(user_id: str | None = None) -> dict:
    """调用 HeyGen API 拉取 voice 列表。"""
    if not user_id:
        user_id = ""
    if _cli_connection() is not None:
        try:
            return _cli_voices()
        except RuntimeError as e:
            return {"success": False, "error": str(e), "voices": []}
    try:
        acct = _account_full(user_id)
    except RuntimeError as e:
        return {"success": False, "error": str(e), "voices": []}

    try:
        payload = _http_json(
            f"{HEYGEN_API_BASE}/{HEYGEN_VERSION}/voices",
            acct["api_key"],
            timeout=20,
        )
    except Exception as e:
        logger.warning(f"[heygen] list_voices failed: {e}")
        return {"success": False, "error": str(e), "voices": []}

    raw = (payload.get("data") or {}).get("voices") or payload.get("voices") or []
    voices = [
        {
            "voice_id": v.get("voice_id") or v.get("id") or "",
            "name": v.get("name") or v.get("display_name") or "",
            "language": (v.get("language") or v.get("locale") or ""),
            "gender": v.get("gender") or "",
            "preview_url": v.get("preview_audio") or v.get("preview_url") or "",
            "type": "user" if v.get("is_custom") else "library",
        }
        for v in raw
        if v.get("voice_id") or v.get("id")
    ]
    return {"success": True, "voices": voices, "count": len(voices)}


def save_avatar_profile(
    name: str,
    avatar_id: str,
    voice_id: str = "",
    aspect_ratio: str = "9:16",
    user_id: str | None = None,
    preview_url: str = "",
) -> dict:
    """保存一个可复用的 HeyGen 数字人配置。"""
    if not name or not avatar_id:
        return {"success": False, "error": "name 和 avatar_id 必填"}
    if not user_id:
        user_id = ""

    profile_id = f"prof_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"
    conn = _db()
    try:
        # 同名 profile 自动覆盖
        existing = conn.execute(
            """SELECT id FROM heygen_avatar_profiles
               WHERE user_id=? AND name=?""",
            (user_id, name),
        ).fetchone()
        if existing:
            profile_id = existing["id"]
            conn.execute(
                """UPDATE heygen_avatar_profiles
                   SET avatar_id=?, voice_id=?, aspect_ratio=?, preview_url=?,
                       metadata_json=?, updated_at=CURRENT_TIMESTAMP
                   WHERE id=?""",
                (avatar_id, voice_id, aspect_ratio, preview_url,
                 json.dumps({"source": "manual"}, ensure_ascii=False),
                 profile_id),
            )
        else:
            conn.execute(
                """INSERT INTO heygen_avatar_profiles
                   (id, user_id, name, avatar_id, voice_id, aspect_ratio,
                    preview_url, metadata_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (profile_id, user_id, name, avatar_id, voice_id, aspect_ratio,
                 preview_url,
                 json.dumps({"source": "manual"}, ensure_ascii=False)),
            )
        conn.commit()
    finally:
        conn.close()

    return {
        "success": True,
        "id": profile_id,
        "name": name,
        "avatar_id": avatar_id,
        "voice_id": voice_id,
        "aspect_ratio": aspect_ratio,
    }


def list_avatar_profiles(user_id: str | None = None) -> dict:
    """列出用户保存的 HeyGen 数字人配置。"""
    if not user_id:
        user_id = ""
    conn = _db()
    try:
        rows = conn.execute(
            """SELECT id, name, avatar_id, voice_id, aspect_ratio,
                      preview_url, metadata_json, created_at, updated_at
               FROM heygen_avatar_profiles
               WHERE ? = '' OR user_id = ?
               ORDER BY updated_at DESC""",
            (user_id, user_id),
        ).fetchall()
    finally:
        conn.close()
    return {
        "success": True,
        "profiles": [dict(r) for r in rows],
        "count": len(rows),
    }


def delete_avatar_profile(profile_id: str, user_id: str | None = None) -> dict:
    """删除一个保存的 HeyGen 数字人配置。"""
    if not user_id:
        user_id = ""
    if not profile_id:
        return {"success": False, "error": "profile_id 必填"}
    conn = _db()
    try:
        cur = conn.execute(
            "DELETE FROM heygen_avatar_profiles WHERE id=? AND (? = '' OR user_id=?)",
            (profile_id, user_id, user_id),
        )
        conn.commit()
    finally:
        conn.close()
    return {"success": True, "deleted": cur.rowcount}


def delete_account(user_id: str | None = None) -> dict:
    """删除已保存的 HeyGen API Key（清后端存储,不只清前端内存）。

    C1 验收要求:清除 HeyGen Key 必须调用后端删除接口。
    """
    if not user_id:
        user_id = ""
    conn = _db()
    try:
        cur = conn.execute(
            """UPDATE provider_accounts
               SET status='deleted', updated_at=CURRENT_TIMESTAMP
               WHERE provider='heygen' AND status='active'
                 AND (? = '' OR user_id=?)""",
            (user_id, user_id),
        )
        conn.commit()
    finally:
        conn.close()
    return {"success": True, "deleted": cur.rowcount, "provider": "heygen"}


# ── 提交 / 轮询 / 下载 ─────────────────────────────────
def _log_usage(
    user_id: str,
    provider_job_id: str,
    local_job_id: str,
    status: str,
    request_body: dict,
    response: dict,
    estimated_seconds: float = 0.0,
) -> None:
    """写入 provider_usage_logs；写 masked key,不写 api_key。"""
    safe_request = dict(request_body or {})
    safe_request.pop("api_key", None)
    safe_request.pop("apiKey", None)
    log_id = f"log_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"
    conn = _db()
    try:
        conn.execute(
            """INSERT INTO provider_usage_logs
               (id, user_id, provider, provider_job_id, local_job_id,
                status, estimated_seconds, request_json, response_json)
               VALUES (?, ?, 'heygen', ?, ?, ?, ?, ?, ?)""",
            (log_id, user_id, provider_job_id, local_job_id, status,
             float(estimated_seconds),
             json.dumps(safe_request, ensure_ascii=False),
             json.dumps(response or {}, ensure_ascii=False)),
        )
        conn.commit()
    finally:
        conn.close()


def submit_video(
    script_text: str = "",
    audio_file: str = "",
    avatar_id: str = "",
    voice_id: str = "",
    title: str = "",
    aspect_ratio: str = "9:16",
    user_id: str | None = None,
) -> dict:
    """提交 HeyGen 视频生成任务，返回 provider_job_id。

    只支持本机第 3 步生成的音频驱动。提交 body 使用 audio_asset_id，
    与 script / voice_id 互斥，保证口型、音频和后续字幕来自同一条音频。
    """
    if not user_id:
        user_id = ""

    if not avatar_id:
        return {"success": False, "error": "avatar_id 必填"}
    if not audio_file or not os.path.isfile(audio_file):
        return {"success": False, "error": "请先在第 3 步生成声音；HeyGen 不会改用文本或默认音色"}

    # OAuth flow uses the official CLI and deliberately waits for a terminal
    # result, so the local queue never needs browser cookies or a raw API key.
    if _cli_connection() is not None:
        body = {"type": "avatar", "avatar_id": avatar_id}
        try:
            audio_asset_id = _cli_upload_audio_asset(audio_file)
            body = {
                "type": "avatar",
                "avatar_id": avatar_id,
                "audio_asset_id": audio_asset_id,
                "resolution": "720p",
                "aspect_ratio": aspect_ratio,
                "background": {"type": "color", "value": "#0a0a0a"},
                "output_format": "mp4",
            }
            if title:
                body["title"] = str(title)[:120]
            payload = _cli_json(
                ["video", "create", "--data", json.dumps(body, ensure_ascii=False), "--wait", "--timeout", "30m"],
                timeout=1860,
            )
        except RuntimeError as e:
            _log_usage(user_id, "", "", "failed", body, {"error": str(e)})
            return {"success": False, "error": str(e)}
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        video_url = _nested_value(data, "captioned_video_url", "video_url", "url")
        provider_job_id = _nested_value(data, "video_id", "id") or f"cli_{int(time.time())}"
        if not video_url:
            _log_usage(user_id, provider_job_id, "", "failed", body, payload)
            return {"success": False, "error": "HeyGen 已完成但未返回视频地址"}
        _log_usage(user_id, provider_job_id, "", "completed", body, payload)
        return {"success": True, "provider_job_id": str(provider_job_id), "provider": "heygen_cli", "video_url": str(video_url), "raw": payload}

    return {"success": False, "error": "HeyGen 网站账号未连接。请先在本机完成 heygen auth login --oauth 后重试。"}

def get_video_status(
    provider_job_id: str,
    user_id: str | None = None,
) -> dict:
    """轮询 HeyGen 任务状态。

    返回 status ∈ {pending, processing, completed, failed}，completed
    时附 video_url。
    """
    if not user_id:
        user_id = ""
    if not provider_job_id:
        return {"success": False, "error": "provider_job_id 必填"}

    try:
        acct = _account_full(user_id)
    except RuntimeError as e:
        return {"success": False, "error": str(e)}

    try:
        payload = _http_json(
            f"{HEYGEN_API_BASE}/{HEYGEN_VERSION}/videos/{provider_job_id}",
            acct["api_key"],
            timeout=20,
        )
    except Exception as e:
        return {"success": False, "error": str(e)}

    data = payload.get("data") or {}
    raw_status = (data.get("status") or "").lower()
    if not raw_status:
        if data.get("failure_code") or data.get("failure_message"):
            raw_status = "failed"
        elif data.get("video_url") or data.get("captioned_video_url"):
            raw_status = "completed"
        else:
            raw_status = "processing"
    status_map = {
        "pending": "pending",
        "waiting": "pending",
        "queued": "pending",
        "processing": "processing",
        "running": "processing",
        "in_progress": "processing",
        "completed": "completed",
        "success": "completed",
        "succeeded": "completed",
        "failed": "failed",
        "error": "failed",
    }
    mapped = status_map.get(raw_status, raw_status or "pending")
    video_url = (
        data.get("captioned_video_url")
        or data.get("video_url")
        or data.get("videoUrl")
        or data.get("url")
        or ((data.get("video") or {}).get("url"))
        or ""
    )
    duration = data.get("duration") or 0
    error_msg = (
        data.get("failure_message")
        or data.get("failure_code")
        or data.get("error")
        or data.get("message")
        if mapped == "failed" else ""
    )

    return {
        "success": True,
        "provider_job_id": provider_job_id,
        "status": mapped,
        "video_url": video_url,
        "duration": duration,
        "error": str(error_msg) if error_msg else "",
    }


def download_video(
    video_url: str,
    output_dir: str,
    filename: str = "",
    user_id: str | None = None,
) -> dict:
    """下载 HeyGen 成片到本地。"""
    if not video_url:
        return {"success": False, "error": "video_url 必填"}
    if not output_dir:
        return {"success": False, "error": "output_dir 必填"}
    os.makedirs(output_dir, exist_ok=True)

    if not filename:
        filename = f"heygen_{int(time.time())}_{uuid.uuid4().hex[:6]}.mp4"
    if not filename.lower().endswith(".mp4"):
        filename = filename + ".mp4"
    output_file = os.path.join(output_dir, filename)

    headers = {"User-Agent": "qingyu-clone/1.0"}
    req = request.Request(video_url, headers=headers)
    try:
        with request.urlopen(req, timeout=300) as resp, open(output_file, "wb") as f:
            total = 0
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                f.write(chunk)
                total += len(chunk)
    except Exception as e:
        try:
            os.remove(output_file)
        except OSError:
            pass
        return {"success": False, "error": f"下载失败: {e}"}

    size = os.path.getsize(output_file)
    return {
        "success": True,
        "output_file": output_file,
        "size": size,
        "video_url": video_url,
    }


# ── 队列 dispatcher 用的包装器 ─────────────────────────
def generate_digital_human_job(
    script_text: str = "",
    audio_file: str = "",
    avatar_id: str = "",
    voice_id: str = "",
    output_dir: str = "",
    title: str = "",
    aspect_ratio: str = "9:16",
    user_id: str | None = None,
    timeout_seconds: int = 1800,
    poll_interval: int = 8,
) -> dict:
    """给 apiQueueModule 用的完整流程：submit → poll → download。

    轮询直到 completed/failed，默认最长 30 分钟。
    HeyGen 失败不会自动 failover，必须显式失败由用户处理 Key / Avatar / Voice。
    """
    if not user_id:
        user_id = ""

    submit = submit_video(
        script_text=script_text,
        audio_file=audio_file,
        avatar_id=avatar_id,
        voice_id=voice_id,
        title=title or "HeyGen数字人口播",
        aspect_ratio=aspect_ratio,
        user_id=user_id,
    )
    if not submit.get("success"):
        return submit
    provider_job_id = submit["provider_job_id"]

    # CLI --wait returns a completed asset synchronously; reuse the existing
    # downloader and do not re-poll a second API transport.
    if submit.get("provider") == "heygen_cli":
        if not output_dir:
            output_dir = os.path.expanduser("~/Library/Application Support/qingyu-clone/heygen_output")
        dl = download_video(submit.get("video_url", ""), output_dir, f"{provider_job_id}.mp4", user_id)
        if not dl.get("success"):
            return {"success": False, "error": dl.get("error", "下载失败"), "provider_job_id": provider_job_id}
        return {"success": True, "output_file": dl["output_file"], "provider": "heygen_cli", "provider_job_id": provider_job_id, "video_url": submit.get("video_url", ""), "size": dl.get("size", 0)}

    deadline = time.time() + max(60, int(timeout_seconds))
    last_status = "pending"
    while time.time() < deadline:
        time.sleep(max(2, int(poll_interval)))
        status_resp = get_video_status(provider_job_id, user_id=user_id)
        if not status_resp.get("success"):
            continue
        last_status = status_resp.get("status", "pending")
        if last_status == "completed":
            video_url = status_resp.get("video_url") or ""
            if not video_url:
                _log_usage(
                    user_id, provider_job_id, "", "failed",
                    {"submit": True},
                    {"status": "completed_no_url", **status_resp},
                )
                return {
                    "success": False,
                    "error": "HeyGen 返回 completed 但未提供 video_url",
                    "provider_job_id": provider_job_id,
                    "status": "failed",
                }
            if not output_dir:
                output_dir = os.path.expanduser(
                    "~/Library/Application Support/qingyu-clone/heygen_output"
                )
            dl = download_video(
                video_url=video_url,
                output_dir=output_dir,
                filename=f"{provider_job_id}.mp4",
                user_id=user_id,
            )
            if not dl.get("success"):
                _log_usage(
                    user_id, provider_job_id, "", "failed",
                    {"submit": True, "video_url": video_url},
                    {"status": "download_failed", **dl},
                )
                return {
                    "success": False,
                    "error": dl.get("error", "下载失败"),
                    "provider_job_id": provider_job_id,
                    "status": "failed",
                }
            _log_usage(
                user_id, provider_job_id, "", "completed",
                {"submit": True, "video_url": video_url},
                {"status": "completed", "output_file": dl["output_file"]},
                estimated_seconds=status_resp.get("duration", 0) or 0,
            )
            return {
                "success": True,
                "output_file": dl["output_file"],
                "provider": "heygen",
                "provider_job_id": provider_job_id,
                "video_url": video_url,
                "size": dl.get("size", 0),
            }
        if last_status == "failed":
            _log_usage(
                user_id, provider_job_id, "", "failed",
                {"submit": True},
                {"status": "failed", **status_resp},
            )
            return {
                "success": False,
                "error": f"HeyGen 失败: {status_resp.get('error') or status_resp.get('status')}",
                "provider_job_id": provider_job_id,
                "status": "failed",
            }

    _log_usage(
        user_id, provider_job_id, "", "timeout",
        {"submit": True},
        {"status": "timeout", "last_status": last_status},
    )
    return {
        "success": False,
        "error": f"HeyGen 轮询超时（>={timeout_seconds}s）",
        "provider_job_id": provider_job_id,
        "status": "timeout",
    }


def test_connection(api_key: str = "", user_id: str | None = None) -> dict:
    """测试保存的或临时传入的 API Key 是否可用。"""
    if not api_key and _cli_connection() is not None:
        return {"success": True, "connection_mode": "oauth", "message": "HeyGen 网站账号连接正常"}
    if not api_key:
        # 用已保存的
        try:
            acct = _account_full(user_id)
            api_key = acct["api_key"]
        except RuntimeError as e:
            return {"success": False, "error": str(e)}
    if not api_key:
        return {"success": False, "error": "API Key 缺失"}

    try:
        payload = _http_json(
            f"{HEYGEN_API_BASE}/{HEYGEN_VERSION}/voices",
            api_key,
            timeout=15,
        )
    except Exception as e:
        return {"success": False, "error": str(e)}

    return {
        "success": True,
        "api_key_masked": _mask_key(api_key),
        "message": "连接正常",
    }


def begin_oauth_login() -> dict:
    """Open the official HeyGen OAuth page without persisting a browser cookie."""
    cli = _heygen_cli()
    if not cli:
        return {"success": False, "error": "未安装 HeyGen CLI"}
    try:
        subprocess.Popen(
            [cli, "auth", "login", "--oauth"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as e:
        return {"success": False, "error": f"无法打开 HeyGen 登录页: {e}"}
    return {"success": True, "message": "已打开 HeyGen 网站，请完成登录后点击“检查连接”"}
