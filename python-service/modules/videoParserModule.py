"""
视频文案提取 — copypilot API + LLM 回退
"""
import re, json, subprocess, os, tempfile, sqlite3


def parse(share_url: str = "", share_link: str = ""):
    raw = share_url or share_link
    if not raw: return fail("请输入分享链接")
    platform = "douyin" if any(k in raw for k in ["douyin","v.douyin","抖音",":/ "]) else "text"

    # 1. 试 copypilot API
    text = _curl_api("https://copypilot.cc/api/extract",
                     {"url": raw, "type": "link"},
                     {"Origin": "https://copypilot.cc", "Referer": "https://copypilot.cc/"})
    if text: return ok(text, text[:50])

    # 2. 试 LLM 提取
    text = _llm_via_curl(raw)
    if text: return ok(text, text[:50])

    # 3. 正则清理
    text = _clean(raw)
    return ok(text, text[:50])


def transcribe_file(file_path=""):
    """上传文件 → 音频 → ASR"""
    if not file_path or not os.path.exists(file_path):
        return fail("文件不存在")
    with tempfile.TemporaryDirectory() as td:
        audio = os.path.join(td, "a.wav")
        r = subprocess.run(["ffmpeg","-y","-i",file_path,"-vn","-ac","1","-ar","16000",audio],
                         capture_output=True, text=True, timeout=120)
        if r.returncode != 0: return fail("音频提取失败")
        text = _asr(audio) or ""
        return ok(text, text[:50])


# ── 工具函数 ──

def _curl_api(url, data, extra_headers=None):
    """用 curl 调 HTTP API"""
    headers = ["-H", "Content-Type: application/json"]
    if extra_headers:
        for k, v in extra_headers.items():
            headers += ["-H", f"{k}: {v}"]
    result = subprocess.run(
        ["curl", "-s", "--max-time", "20", "-X", "POST", url] + headers +
        ["-d", json.dumps(data)],
        capture_output=True, text=True, timeout=25
    )
    if result.returncode != 0 or not result.stdout.strip():
        return ""
    try:
        d = json.loads(result.stdout)
        # 尝试各种可能的返回格式
        for key in ["text", "content", "description", "title"]:
            if key in d and d[key]: return str(d[key])
        if "data" in d:
            dd = d["data"]
            for key in ["text", "transcript", "content", "description", "title"]:
                if key in dd and dd[key]: return str(dd[key])
    except:
        pass
    return ""


def _llm_via_curl(raw):
    """豆包 LLM 提取"""
    key = _db_key("huoshan_api_key")
    if not key: return ""
    prompt = f"从以下抖音分享口令中提取视频描述文案。只去掉口令码、链接、平台引导语，保留#话题和完整描述。直接输出:\n{raw}"
    body = json.dumps({"model": "doubao-seed-2-0-pro-260215", "input": [{"role": "user", "content": [{"type": "input_text", "text": prompt}]}]})
    result = subprocess.run(
        ["curl", "-s", "--max-time", "20", "-X", "POST",
         "https://ark.cn-beijing.volces.com/api/v3/responses",
         "-H", f"Authorization: Bearer {key}",
         "-H", "Content-Type: application/json", "-d", body],
        capture_output=True, text=True, timeout=25
    )
    try:
        d = json.loads(result.stdout)
        for item in d.get("output", []):
            if item["type"] == "message":
                return item["content"][0]["text"].strip()
    except: pass
    return ""


def _asr(path):
    """DASHSCOPE ASR"""
    import dashscope
    key = _db_key("aliyun_api_key")
    if not key: return ""
    dashscope.api_key = key
    try:
        task = dashscope.audio.asr.Transcription.async_call(
            model="paraformer-v2", file_urls=[f"file://{path}"], language_hints=["zh"])
        r = dashscope.audio.asr.Transcription.wait(task)
        return r.get("output",{}).get("results",[{}])[0].get("transcription",{}).get("text","")
    except: return ""


def _clean(raw):
    raw = re.sub(r'https?://[^\s]+', '', raw)
    raw = re.sub(r'复制此(链接|口令).*', '', raw)
    raw = re.sub(r'打开\S+搜索.*', '', raw)
    raw = re.sub(r'^[\d.]+\s+.*?[A-Za-z0-9]{2,10}:/[^#@一-鿿]*', '', raw)
    return raw.strip() or raw


def _db_key(name):
    try:
        db = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")
        return sqlite3.connect(db).execute("SELECT value FROM config WHERE key=?",(name,)).fetchone()[0]
    except: return ""


def fail(msg): return {"title": msg[:50], "platform": "text", "extracted_text": msg, "description": msg}
def ok(text, title): return {"title": title, "platform": "douyin", "extracted_text": text, "description": text}
