"""
视频解析 - 抖音分享口令/链接 → 视频URL + 文案

支持:
1. 抖音分享口令解析（HTTP 拉取）
2. 本地音视频文件 → 逐字稿（ASR）
3. 链接验证
"""
import os
import re
import json
import sqlite3
import subprocess
import tempfile
import logging
import importlib

# R2-fix1 §1.7: 走共享路径解析器
from _ffmpeg_resolver import resolve_ffmpeg as _which_ffmpeg

logger = logging.getLogger("videoParserModule")

SUPPORTED_COOKIE_BROWSERS = ("chrome", "edge", "safari", "firefox", "chromium")

# 模块级 ffmpeg 二进制路径
_FFMPEG_BIN = _which_ffmpeg() or "ffmpeg"

# ─── 工具函数 ───────────────────────────────────────
def _db_key(name):
    try:
        db = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")
        return sqlite3.connect(db).execute(
            "SELECT value FROM config WHERE key=?", (name,)
        ).fetchone()[0]
    except Exception:
        return ""


def _db_config(name, default=""):
    value = _db_key(name)
    return value if value not in (None, "") else default


def get_douyin_cookie_status():
    """返回抖音下载登录态配置状态。不会暴露 Cookie 明文。"""
    mode = _db_config("douyin_cookie_mode", "browser")
    browser = _db_config("douyin_cookie_browser", "auto")
    profile = _db_config("douyin_cookie_profile", "")
    raw = _db_key("douyin_cookie_raw")
    enabled = mode != "none"
    return {
        "enabled": enabled,
        "mode": mode,
        "browser": browser,
        "profile": profile,
        "manual_cookie_saved": bool(raw),
        "manual_cookie_length": len(raw or ""),
        "supported_browsers": list(SUPPORTED_COOKIE_BROWSERS),
        "message": _cookie_status_message(mode, browser, bool(raw)),
    }


def _cookie_status_message(mode, browser, has_raw):
    if mode == "none":
        return "未启用 Cookie，抖音可能只能提取分享文案。"
    if mode == "manual":
        return "已保存手动 Cookie。" if has_raw else "手动 Cookie 未填写。"
    if browser == "auto":
        return "将自动尝试读取 Chrome、Edge、Safari、Firefox 浏览器 Cookie。"
    return f"将尝试读取 {browser} 浏览器 Cookie。"


def _curl(url, data=None, extra_headers=None, timeout=20):
    headers = ["-H", "Content-Type: application/json"]
    if extra_headers:
        for k, v in extra_headers.items():
            headers += ["-H", f"{k}: {v}"]
    args = ["curl", "-s", f"--max-time", str(timeout), "-X", "POST", url] + headers
    if data:
        args += ["-d", json.dumps(data)]
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout + 5)
    return r.stdout.strip()


def _clean(raw):
    """清洗分享口令：去掉链接、平台引导语"""
    raw = re.sub(r"https?://\S+", "", raw)
    raw = re.sub(r"复制\s*此[链接口令].*", "", raw)
    raw = re.sub(r"打开\S+搜索.*", "", raw)
    raw = re.sub(r"^\d+\.\d+\s+.*?[A-Za-z0-9]{2,10}:/\S*", "", raw)
    raw = re.sub(r"^\s*[^一-龥#]{1,60}(?=[一-龥#])", "", raw)
    raw = re.sub(r"#\s*分享", "", raw)
    return raw.strip() or raw


def _share_caption(raw):
    """从完整分享口令里保留用户可见的描述/话题，作为下载或 ASR 失败时的兜底文案。"""
    text = _clean(raw or "")
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return ""
    # 纯链接或平台空标题不当作可用文案。
    if re.fullmatch(r"https?://\S+", text):
        return ""
    if text in ("复制此链接，打开Dou音搜索，直接观看视频！", "打开抖音，直接观看视频！"):
        return ""
    return text


def _caption_transcript(raw, title="", video_url="", warning="", warning_detail=""):
    """把分享口令描述包装成 transcript，前端可直接填入原文案框。"""
    text = _share_caption(raw)
    if not text:
        return None
    user_warning = warning or "没有拿到视频逐字稿，已先提取分享口令里的原文案。"
    return {
        "video_url": video_url or "",
        "title": title or text[:50],
        "platform": "douyin",
        "transcript": {
            "text": text,
            "segments": [{"start": 0, "end": 0, "text": text, "source": "share_caption"}],
            "words": [],
            "duration": 0,
            "engine": "share-caption",
        },
        "extracted_text": text,
        "description": text,
        "fallback_from_share_text": True,
        "warning": user_warning,
        "user_warning": user_warning,
        "warning_detail": warning_detail or "",
    }


# ─── 主要接口 ───────────────────────────────────────
def parse(share_url: str = "", share_text: str = ""):
    """
    解析抖音分享口令或链接，返回文案信息
    返回格式: {"title": "...", "platform": "douyin", "extracted_text": "...", "description": "..."}
    """
    if share_url:
        video_url, title, reason = _parse_url(share_url)
        if video_url:
            return {"video_url": video_url, "title": title, "platform": "douyin", "description": title}
        return fail(f"解析失败:{reason or '请检查链接是否有效'}")
    elif share_text:
        cleaned = _clean(share_text)
        if not cleaned:
            return fail("未能从分享文本中提取到有效文案")
        # 尝试 LLM 提取完整文案
        text = _llm_extract(share_text) or cleaned
        title = text[:50].strip()
        return ok(text, title)
    return fail("share_url 和 share_text 至少传入一个")


def parseAndExtract(share_url: str = ""):
    """
    解析抖音链接，同时下载视频并提取逐字稿
    返回: {"video_url": "...", "title": "...", "transcript": {...}}
    """
    if not share_url:
        raise ValueError("share_url 不能为空")
    video_url, title, reason = _parse_url(share_url)
    # 下载并转音频
    with tempfile.TemporaryDirectory() as td:
        audio = os.path.join(td, "a.wav")
        tmp_video = os.path.join(td, "v.mp4")
        download_error = _download_video(share_url, video_url, tmp_video)
        if download_error:
            fallback = _caption_transcript(
                share_url,
                title=title,
                video_url=video_url,
                warning="视频下载失败，已先提取分享口令文案。请确认浏览器已登录抖音，或在设置里手动粘贴 Cookie。",
                warning_detail=download_error,
            )
            if fallback:
                return fallback
            err_msg = download_error
            if not video_url and reason:
                err_msg = f"{reason}；下载失败：{download_error}"
            return {"video_url": video_url, "title": title, "transcript": None, "error": err_msg, "error_reason": reason or download_error}
        # 提取音频
        r2 = subprocess.run(
            [_FFMPEG_BIN, "-y", "-i", tmp_video, "-vn", "-ac", "1", "-ar", "16000", audio],
            capture_output=True, text=True, timeout=120,
        )
        if r2.returncode != 0:
            return {"video_url": video_url, "title": title, "transcript": None, "error": f"音频提取失败: {r2.stderr[-300:]}"}
        # ASR
        try:
            asr_module = _load_asr_module()
            transcript_context = " ".join(filter(None, [title, _share_caption(share_url)]))
            transcript = asr_module.speechRecognition(audio, language="zh", context=transcript_context)
            if transcript and transcript.get("text"):
                transcript["text"] = _clean_transcript_text(transcript["text"])
                for seg in transcript.get("segments", []):
                    if seg.get("text"):
                        seg["text"] = _clean_transcript_text(seg["text"])
                return {"video_url": video_url, "title": title, "transcript": transcript}
            fallback = _caption_transcript(
                share_url,
                title=title,
                video_url=video_url,
                warning="ASR 没识别到有效语音，已先提取分享口令文案。",
                warning_detail="ASR 返回空文本",
            )
            if fallback:
                return fallback
            return {"video_url": video_url, "title": title, "transcript": transcript}
        except Exception as e:
            logger.warning(f"[parseAndExtract] ASR 失败: {e}")
            fallback = _caption_transcript(
                share_url,
                title=title,
                video_url=video_url,
                warning="ASR 失败，已先提取分享口令文案。",
                warning_detail=str(e),
            )
            if fallback:
                return fallback
            return {"video_url": video_url, "title": title, "transcript": None, "error": f"ASR 失败: {e}"}
    return {"video_url": video_url, "title": title, "transcript": None}


def validateUrl(url: str = ""):
    """验证是否是支持的视频平台链接"""
    patterns = [
        r"douyin\.com",
        r"v\.douyin\.com",
        r"www\.kuaishou\.com",
        r"www\.xiaohongshu\.com",
        r"bilibili\.com",
    ]
    for p in patterns:
        if re.search(p, url):
            return True
    return False


def transcribe_file(file_path: str = ""):
    """本地文件 → 逐字稿"""
    if not file_path or not os.path.exists(file_path):
        raise FileNotFoundError(f"文件不存在: {file_path}")
    with tempfile.TemporaryDirectory() as td:
        audio = os.path.join(td, "a.wav")
        r = subprocess.run(
            [_FFMPEG_BIN, "-y", "-i", file_path, "-vn", "-ac", "1", "-ar", "16000", audio],
            capture_output=True, text=True, timeout=120,
        )
        if r.returncode != 0:
            raise RuntimeError(f"音频提取失败: {r.stderr[:200]}")
        asr_module = _load_asr_module()
        result = asr_module.speechRecognition(audio, language="zh")
        if not result or not result.get("text"):
            raise RuntimeError("语音识别失败：未检测到有效语音内容")
        result["text"] = _clean_transcript_text(result["text"])
        return {
            "title": result["text"][:50],
            "platform": "local",
            "extracted_text": result["text"],
            "description": result["text"],
            "segments": result.get("segments", []),
            "duration": result.get("duration", 0),
            "engine": result.get("engine", "unknown"),
        }


def transcribe_subtitles_file(file_path: str = "", context: str = ""):
    """Local audio/video -> low-memory, timestamped subtitles for composition."""
    if not file_path or not os.path.exists(file_path):
        raise FileNotFoundError(f"文件不存在: {file_path}")
    with tempfile.TemporaryDirectory() as td:
        audio = os.path.join(td, "subtitle_audio.wav")
        r = subprocess.run(
            [_FFMPEG_BIN, "-y", "-i", file_path, "-vn", "-ac", "1", "-ar", "16000", audio],
            capture_output=True, text=True, timeout=120,
        )
        if r.returncode != 0:
            raise RuntimeError(f"音频提取失败: {r.stderr[:200]}")
        result = _load_asr_module().subtitleRecognition(audio, language="zh", context=context)
        if not result or not result.get("segments"):
            raise RuntimeError("字幕识别失败：未检测到带时间戳的语音")
        return {
            "text": result.get("text", ""),
            "segments": result.get("segments", []),
            "duration": result.get("duration", 0),
            "engine": result.get("engine", "unknown"),
            "purpose": "subtitle_alignment",
        }


def _parse_url(raw_url):
    """
    解析抖音分享链接，顺序尝试：
      1. copypilot.cc（最容易挂，但偶尔能用）
      2. 抖音移动端页面 RENDER_DATA / _ROUTER_DATA（Next.js SPA，最稳）
      3. 简易 HTML regex 兜底

    返回 (video_url, title)。失败时通过 get_last_parse_reason() 给上层原因。
    """
    last_reason = ""

    video_url, title, reason = _try_copypilot(raw_url)
    if video_url:
        return video_url, title, ""
    last_reason = reason or last_reason

    video_url, title, reason = _parse_url_ies_share(raw_url)
    if video_url:
        return video_url, title, ""
    last_reason = reason or last_reason

    video_url, title, reason = _parse_url_mobile_page(raw_url)
    if video_url:
        return video_url, title, ""
    last_reason = reason or last_reason

    video_url, title = _parse_url_html_regex(raw_url)
    if video_url:
        return video_url, title, ""

    globals()["_LAST_PARSE_REASON"] = last_reason or "所有解析途径都失败"
    return None, title or "", _LAST_PARSE_REASON


def _load_asr_module():
    """Electron 开发态会热重载当前模块，但依赖模块可能还在 sys.modules 旧缓存里。"""
    import asrModule
    return importlib.reload(asrModule)


_LAST_PARSE_REASON = ""


def get_last_parse_reason() -> str:
    """最近一次失败的解析原因（前端展示用）"""
    return _LAST_PARSE_REASON


def _try_copypilot(raw_url):
    try:
        import requests as req
        MOBILE_UA = (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1"
        )
        r = req.post(
            "https://copypilot.cc/api/extract",
            json={"url": raw_url, "type": "link"},
            headers={"User-Agent": MOBILE_UA},
            timeout=30,
        )
        try:
            d = r.json()
        except Exception:
            return None, "", "copypilot 返回非 JSON（可能服务挂了）"
        video_url = (d.get("data") or {}).get("video_url")
        text = (d.get("data") or {}).get("text") or d.get("text")
        if text:
            return video_url, text[:50].strip(), ""
        return None, "", "copypilot 未返回有效文案"
    except Exception as e:
        logger.warning(f"[_try_copypilot] 失败: {e}")
        return None, "", f"copypilot 异常: {e}"


def _parse_url_ies_share(raw_url):
    """回退路：短链展开后走 iesdouyin share/video，优先拿无水印 play 直链。"""
    url_match = re.search(r"https?://[^\s，。\"\'<>]+", raw_url or "")
    if not url_match:
        return None, "", "分享文本里没有 URL"
    try:
        import requests as req
    except Exception:
        return None, "", "requests 模块不可用"

    mobile_ua = (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) EdgiOS/121.0.2277.107 "
        "Version/17.0 Mobile/15E148 Safari/604.1"
    )
    headers = {
        "User-Agent": mobile_ua,
        "Referer": "https://www.douyin.com/",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    try:
        short_url = url_match.group(0)
        expanded = req.get(short_url, headers=headers, allow_redirects=True, timeout=20).url
        video_id = _extract_douyin_video_id(expanded)
        if not video_id:
            return None, "", f"短链展开后未识别到视频 ID: {expanded}"
        share_url = f"https://www.iesdouyin.com/share/video/{video_id}"
        resp = req.get(share_url, headers=headers, timeout=20)
        if resp.status_code != 200:
            return None, "", f"iesdouyin HTTP {resp.status_code}"
        html = resp.text or ""
        router_match = re.search(
            r"window\._ROUTER_DATA\s*=\s*({[\s\S]+?})\s*</script>",
            html,
            re.I | re.S,
        )
        if not router_match:
            return None, "", "iesdouyin 页面没有 _ROUTER_DATA"
        data = json.loads(router_match.group(1).strip())
        loader = data.get("loaderData") or {}
        video_info = None
        for key in ("video_(id)/page", "note_(id)/page"):
            if key in loader:
                video_info = loader[key].get("videoInfoRes")
                break
        if not video_info:
            return None, "", "iesdouyin 未找到 videoInfoRes"
        item_list = video_info.get("item_list") or []
        if not item_list:
            return None, "", "iesdouyin item_list 为空"
        item = item_list[0]
        title = (item.get("desc") or "").strip()
        play_addr = ((item.get("video") or {}).get("play_addr") or {})
        urls = play_addr.get("url_list") or []
        for candidate in urls:
            if not isinstance(candidate, str):
                continue
            clean = _clean_url(candidate)
            if not _looks_like_video_url(clean):
                continue
            return _prefer_no_watermark_url(clean), title[:50], ""
        return None, title[:50], "iesdouyin 未找到可用 play 地址"
    except Exception as e:
        logger.warning(f"[_parse_url_ies_share] 失败: {e}")
        return None, "", f"iesdouyin 异常: {e}"


def _extract_douyin_video_id(url):
    if not url:
        return ""
    patterns = [
        r"/video/(\d+)",
        r"/note/(\d+)",
        r"modal_id=(\d+)",
        r"aweme_id=(\d+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    path = re.sub(r"[?#].*$", "", url).rstrip("/")
    tail = path.split("/")[-1]
    return tail if re.fullmatch(r"\d{10,}", tail or "") else ""


def _prefer_no_watermark_url(url):
    """抖音 playwm 通常是水印播放地址，play 是无水印直链。"""
    clean = _clean_url(url)
    return clean.replace("/playwm/", "/play/").replace("playwm/?", "play/?")


def _clean_transcript_text(text):
    text = re.sub(r"\s+", "", text or "").strip()
    if not text:
        return ""
    replacements = {
        "傻伤意": "杀伤力",
        "杀伤意": "杀伤力",
        "寄冷漠": "既冷漠",
        "寄一切": "及一切",
        "醫生": "一生",
        "脫底": "托底",
        "拖底": "托底",
        "被他人的期待": "对他人的期待",
        "为他人的期待": "对他人的期待",
        "中期一生": "终其一生",
        "寄託": "寄托",
        "相內求": "向内求",
        "向内疚": "向内求",
        "沒有": "没有",
        "發現": "发现",
        "現實": "现实",
        "關係": "关系",
        "狠狠打烈": "狠狠打脸",
        "打烈": "打脸",
        "生而越急": "生而悦己",
        "便美": "变美",
        "人和关系": "任何关系",
        "记住‧没有人会来‧": "记住，没有人会来。",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return text


def _parse_url_mobile_page(raw_url):
    """回退路 1：抓抖音移动端页面，从 RENDER_DATA / _ROUTER_DATA 里抽 playAddr。"""
    url_match = re.search(r"https?://[^\s，。\"\'<>]+", raw_url or "")
    if not url_match:
        return None, "", "分享文本里没有 URL"
    url = url_match.group(0)

    try:
        import requests as req
    except Exception:
        return None, "", "requests 模块不可用"

    MOBILE_UA = (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1"
    )
    headers = {
        "User-Agent": MOBILE_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    try:
        resp = req.get(url, headers=headers, allow_redirects=True, timeout=20)
    except Exception as e:
        logger.warning(f"[_parse_url_mobile_page] 请求失败: {e}")
        return None, "", f"抖音页面请求失败: {e}"
    if resp.status_code != 200:
        return None, "", f"抖音页面 HTTP {resp.status_code}"

    html = resp.text or ""
    title = ""
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    if title_match:
        title = re.sub(r"\s+", " ", title_match.group(1)).strip()[:50]

    # 路径 A：<script id="RENDER_DATA">base64</script>
    render_match = re.search(
        r'<script[^>]+id=["\']RENDER_DATA["\'][^>]*>([^<]+)</script>',
        html, re.I | re.S,
    )
    if render_match:
        try:
            import base64, json as jsonlib
            decoded = base64.b64decode(render_match.group(1)).decode("utf-8", errors="ignore")
            url_v = _find_play_url_in_blob(decoded)
            if url_v:
                return url_v, title, ""
            try:
                parsed = jsonlib.loads(decoded)
                url_v = _find_play_url_in_blob(parsed)
                if url_v:
                    return url_v, title, ""
            except Exception:
                pass
        except Exception as e:
            logger.warning(f"[_parse_url_mobile_page] RENDER_DATA 解码失败: {e}")

    # 路径 B：window._ROUTER_DATA = {...}
    router_match = re.search(
        r"window\._ROUTER_DATA\s*=\s*({[\s\S]+?})\s*</script>",
        html, re.I | re.S,
    )
    if router_match:
        try:
            import json as jsonlib
            blob = jsonlib.loads(router_match.group(1))
            url_v = _find_play_url_in_blob(blob)
            if url_v:
                return url_v, title, ""
        except Exception as e:
            logger.warning(f"[_parse_url_mobile_page] _ROUTER_DATA 解析失败: {e}")

    if title and title != "【抖音】记录美好生活":
        return None, title, ""

    return None, title or "", "抖音页面里没找到 video playAddr"


def _find_play_url_in_blob(blob):
    """递归在 JSON / 字符串里找 play_addr / playAddr / url_list 的视频 URL。"""
    if isinstance(blob, dict):
        for k, v in blob.items():
            if k in ("play_addr", "playAddr") and isinstance(v, dict):
                url_list = v.get("url_list") or v.get("urlList")
                if isinstance(url_list, list) and url_list:
                    u = url_list[0]
                    if isinstance(u, str) and _looks_like_video_url(u):
                        return _clean_url(u)
            if k == "url_list" and isinstance(v, list) and v:
                first = v[0]
                if isinstance(first, str) and _looks_like_video_url(first):
                    return _clean_url(first)
                if isinstance(first, dict):
                    res = _find_play_url_in_blob(first)
                    if res:
                        return res
            res = _find_play_url_in_blob(v)
            if res:
                return res
    elif isinstance(blob, list):
        for item in blob:
            res = _find_play_url_in_blob(item)
            if res:
                return res
    return None


def _clean_url(u: str) -> str:
    if not u:
        return ""
    return u.replace("\\/", "/").replace("\\u002F", "/").strip()


def _looks_like_video_url(u: str) -> bool:
    if not u:
        return False
    clean = _clean_url(u).lower()
    if any(ext in clean for ext in (".jpeg", ".jpg", ".png", ".webp", ".gif")):
        return False
    return any(token in clean for token in (".mp4", "playwm", "play/?", "video/tos", "mime_type=video"))


def _parse_url_html_regex(raw_url):
    """回退路 2：纯正则从 HTML 里抠 playAddr（最弱，仅做兜底）"""
    url_match = re.search(r"https?://[^\s，。\"\'<>]+", raw_url or "")
    if not url_match:
        return None, ""
    url = url_match.group(0)
    try:
        import requests as req
        MOBILE_UA = (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1"
        )
        resp = req.get(url, headers={"User-Agent": MOBILE_UA}, allow_redirects=True, timeout=20)
        html = resp.text or ""
        title = ""
        title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        if title_match:
            title = re.sub(r"\s+", " ", title_match.group(1)).strip()[:50]
        for pattern in [
            r"\"playAddr\"\s*:\s*\"([^\"]+)\"",
            r"\"play_addr\"\s*:\s*\{[^{}]*\"url_list\"\s*:\s*\[\"([^\"]+)\"",
            r"(https?://[^\"\']+?\.mp4[^\"\']*)",
        ]:
            match = re.search(pattern, html)
            if match:
                return (_clean_url(match.group(1)), title)
        return None, title
    except Exception as e:
        logger.warning(f"[_parse_url_html_regex] 失败: {e}")
        return None, ""




def _download_video(source_url, video_url, output_path):
    """下载视频到 output_path，成功返回空字符串，失败返回原因。"""
    if video_url:
        r = subprocess.run(
            [
                "curl",
                "-L",
                "-s",
                "--max-time",
                "90",
                "-A",
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15",
                "-H",
                "Referer: https://www.douyin.com/",
                "-o",
                output_path,
                _prefer_no_watermark_url(video_url),
            ],
            capture_output=True,
            text=True,
            timeout=95,
        )
        if r.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 1024 * 100:
            return ""
        logger.warning(f"[_download_video] 直链下载失败: {r.stderr[-200:]}")

    url_match = re.search(r"https?://[^\s，。\"'<>]+", source_url or "")
    if not url_match:
        return "没有找到完整视频链接"

    page_url = url_match.group(0)
    errors = []
    try:
        from yt_dlp import YoutubeDL
    except Exception as e:
        logger.warning(f"[_download_video] yt-dlp 不可用: {e}")
        return f"yt-dlp 不可用: {e}"

    for label, opts in _yt_dlp_option_chain(output_path):
        try:
            with YoutubeDL(opts) as ydl:
                ydl.download([page_url])
            if os.path.exists(output_path) and os.path.getsize(output_path) > 1024 * 100:
                logger.info(f"[_download_video] yt-dlp 下载成功: {label}")
                return ""
            errors.append(f"{label}: 未下载到有效视频文件")
        except Exception as e:
            detail = str(e).strip()
            logger.warning(f"[_download_video] yt-dlp 失败({label}): {detail}")
            errors.append(f"{label}: {detail[:240]}")

    return "视频下载失败：" + "；".join(errors[-4:])


def _yt_dlp_base_opts(output_path):
    return {
        "outtmpl": output_path,
        "format": "mp4/bestvideo+bestaudio/best",
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "retries": 2,
        "socket_timeout": 30,
    }


def _yt_dlp_option_chain(output_path):
    """按配置生成 yt-dlp 下载策略：浏览器 Cookie → 手动 Cookie → 无 Cookie。"""
    mode = _db_config("douyin_cookie_mode", "browser")
    browser = _db_config("douyin_cookie_browser", "auto").lower().strip()
    profile = _db_config("douyin_cookie_profile", "").strip() or None
    raw_cookie = (_db_key("douyin_cookie_raw") or "").strip()
    yielded = []

    def add(label, opts):
        key = json.dumps(opts, sort_keys=True, default=str)
        if key in yielded:
            return
        yielded.append(key)
        chain.append((label, opts))

    chain = []
    base = _yt_dlp_base_opts(output_path)

    if mode == "browser":
        browsers = SUPPORTED_COOKIE_BROWSERS if browser == "auto" else (browser,)
        for b in browsers:
            if b not in SUPPORTED_COOKIE_BROWSERS:
                continue
            opts = {**base, "cookiesfrombrowser": (b, profile, None, None)}
            label = f"浏览器Cookie({b}{':' + profile if profile else ''})"
            add(label, opts)
        if raw_cookie:
            add("手动Cookie", _opts_with_manual_cookie(base, raw_cookie))
    elif mode == "manual" and raw_cookie:
        add("手动Cookie", _opts_with_manual_cookie(base, raw_cookie))

    add("无Cookie", base)
    return chain


def _opts_with_manual_cookie(base_opts, raw_cookie):
    opts = dict(base_opts)
    opts["http_headers"] = {
        "Cookie": raw_cookie,
        "User-Agent": (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1"
        ),
        "Referer": "https://www.douyin.com/",
    }
    return opts


def _llm_extract(raw):
    """用豆包 LLM 从分享口令中提取纯文案"""
    key = _db_key("huoshan_api_key")
    if not key:
        return None
    prompt = (
        f"从以下抖音分享口令中提取视频描述文案。"
        f"只去掉口令码、链接、平台引导语，保留#话题和完整描述。直接输出文案:\n{raw}"
    )
    body = json.dumps({
        "model": "doubao-seed-2-0-pro-260215",
        "input": [{"role": "user", "content": [{"type": "input_text", "text": prompt}]}],
    })
    result = subprocess.run(
        [
            "curl", "-s", "--max-time", "20", "-X", "POST",
            "https://ark.cn-beijing.volces.com/api/v3/responses",
            "-H", f"Authorization: Bearer {key}",
            "-H", "Content-Type: application/json",
            "-d", body,
        ],
        capture_output=True, text=True, timeout=25,
    )
    try:
        d = json.loads(result.stdout)
        for item in d.get("output", []):
            if item["type"] == "message":
                return item["content"][0]["text"].strip()
    except Exception:
        pass
    return None


# ─── 返回格式 ───────────────────────────────────────
def ok(text, title):
    return {
        "title": title,
        "platform": "douyin",
        "extracted_text": text,
        "description": text,
    }


def fail(msg):
    return {
        "title": msg[:50],
        "platform": "text",
        "error": msg,
    }
