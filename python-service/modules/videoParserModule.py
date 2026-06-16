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

logger = logging.getLogger("videoParserModule")

# ─── 工具函数 ───────────────────────────────────────
def _db_key(name):
    try:
        db = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")
        return sqlite3.connect(db).execute(
            "SELECT value FROM config WHERE key=?", (name,)
        ).fetchone()[0]
    except Exception:
        return ""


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
    return raw.strip() or raw


# ─── 主要接口 ───────────────────────────────────────
def parse(share_url: str = "", share_text: str = ""):
    """
    解析抖音分享口令或链接，返回文案信息
    返回格式: {"title": "...", "platform": "douyin", "extracted_text": "...", "description": "..."}
    """
    if share_url:
        video_url, title = _parse_url(share_url)
        if video_url:
            return {"video_url": video_url, "title": title, "platform": "douyin", "description": title}
        return fail("解析失败，请检查链接是否有效")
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
    video_url, title = _parse_url(share_url)
    # 下载并转音频
    with tempfile.TemporaryDirectory() as td:
        audio = os.path.join(td, "a.wav")
        tmp_video = os.path.join(td, "v.mp4")
        download_error = _download_video(share_url, video_url, tmp_video)
        if download_error:
            return {"video_url": video_url, "title": title, "transcript": None, "error": download_error}
        # 提取音频
        r2 = subprocess.run(
            ["ffmpeg", "-y", "-i", tmp_video, "-vn", "-ac", "1", "-ar", "16000", audio],
            capture_output=True, text=True, timeout=120,
        )
        if r2.returncode != 0:
            return {"video_url": video_url, "title": title, "transcript": None, "error": f"音频提取失败: {r2.stderr[-300:]}"}
        # ASR
        try:
            from asrModule import speechRecognition
            transcript = speechRecognition(audio)
            return {"video_url": video_url, "title": title, "transcript": transcript}
        except Exception as e:
            logger.warning(f"[parseAndExtract] ASR 失败: {e}")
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
            ["ffmpeg", "-y", "-i", file_path, "-vn", "-ac", "1", "-ar", "16000", audio],
            capture_output=True, text=True, timeout=120,
        )
        if r.returncode != 0:
            raise RuntimeError(f"音频提取失败: {r.stderr[:200]}")
        from asrModule import speechRecognition
        result = speechRecognition(audio)
        if not result or not result.get("text"):
            raise RuntimeError("语音识别失败：未检测到有效语音内容")
        return {
            "title": result["text"][:50],
            "platform": "local",
            "extracted_text": result["text"],
            "description": result["text"],
            "segments": result.get("segments", []),
            "duration": result.get("duration", 0),
            "engine": result.get("engine", "unknown"),
        }


# ─── 内部解析 ───────────────────────────────────────
def _parse_url(raw_url):
    """
    解析抖音分享链接，返回 (video_url, title)
    优先 copypilot API；回退时用 httpx + pyexecjs 解析移动端页面
    """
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
        d = r.json()
        video_url = None
        text = None
        if d.get("data", {}).get("video_url"):
            video_url = d["data"]["video_url"]
        if d.get("data", {}).get("text"):
            text = d["data"]["text"]
        elif d.get("text"):
            text = d["text"]
        if text:
            return video_url, text[:50].strip()
    except Exception as e:
        logger.warning(f"[_parse_url] copypilot 失败: {e}")

    # 回退：通过移动端页面解析
    return _parse_url_fallback(raw_url)


def _parse_url_fallback(raw_url):
    """
    保守回退解析：只做链接抽取、跳转跟随和标题读取。
    抖音页面结构经常变化，拿不到真实视频直链时返回 (None, title)，交给前端提示用户上传视频或换有效链接。
    """
    url_match = re.search(r"https?://[^\s，。\"'<>]+", raw_url or "")
    if not url_match:
        return None, ""

    url = url_match.group(0)
    try:
        import requests as req

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1"
            )
        }
        resp = req.get(url, headers=headers, allow_redirects=True, timeout=20)
        html = resp.text or ""
        title = ""
        title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        if title_match:
            title = re.sub(r"\s+", " ", title_match.group(1)).strip()

        for pattern in [
            r'"playAddr"\s*:\s*"([^"]+)"',
            r'"play_addr"\s*:\s*\{[^{}]*"url_list"\s*:\s*\["([^"]+)"',
            r'(https?://[^"\']+?\.mp4[^"\']*)',
        ]:
            match = re.search(pattern, html)
            if match:
                video_url = match.group(1).replace(r"\u002F", "/").replace("\\/", "/")
                return video_url, title[:50]
        return None, title[:50]
    except Exception as e:
        logger.warning(f"[_parse_url_fallback] 失败: {e}")
        return None, ""


def _download_video(source_url, video_url, output_path):
    """下载视频到 output_path，成功返回空字符串，失败返回原因。"""
    if video_url:
        r = subprocess.run(
            ["curl", "-L", "-s", "--max-time", "90", "-o", output_path, video_url],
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

    try:
        from yt_dlp import YoutubeDL

        ydl_opts = {
            "outtmpl": output_path,
            "format": "mp4/bestvideo+bestaudio/best",
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "retries": 2,
        }
        with YoutubeDL(ydl_opts) as ydl:
            ydl.download([url_match.group(0)])
        if os.path.exists(output_path) and os.path.getsize(output_path) > 1024 * 100:
            return ""
        return "yt-dlp 未下载到有效视频文件"
    except Exception as e:
        logger.warning(f"[_download_video] yt-dlp 失败: {e}")
        return f"视频下载失败: {e}"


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
