"""
视频文案提取 — 火山引擎 LLM 智能提取
"""
import os, sqlite3


def parse(share_url: str = "", share_link: str = ""):
    text = share_url or share_link
    if not text:
        return fail("请输入分享链接")

    platform = "douyin" if any(k in text for k in ["douyin","v.douyin","抖音",":/ "]) else "text"

    # 用 LLM 提取纯净文案
    content = _llm_extract(text)
    return {
        "title": content[:50] if content else "输入内容",
        "platform": platform,
        "description": content,
        "extracted_text": content
    }


def _llm_extract(raw: str):
    """用豆包 LLM 提取并清理文案"""
    try:
        import requests, json
        key = _get_key("huoshan_api_key")
        if not key:
            return _fallback(raw)

        resp = requests.post(
            "https://ark.cn-beijing.volces.com/api/v3/responses",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": "doubao-seed-2-0-pro-260215",
                "input": [{"role": "user", "content": [{"type": "input_text", "text": f"""从以下抖音分享口令中提取纯净的口播文案描述。
要求：
1. 去掉所有技术性内容（链接、口令码、时间戳、":"、"/"等符号）
2. 去掉所有话题标签（#xxx）
3. 去掉平台引导语（"复制此链接"等）
4. 只保留视频作者写的描述文案
5. 直接输出结果，不要任何解释

分享口令：
{raw}"""}]}]
            },
            timeout=15
        )
        data = resp.json()
        for item in data.get("output", []):
            if item["type"] == "message":
                return item["content"][0]["text"].strip()
        return _fallback(raw)
    except:
        return _fallback(raw)


def _fallback(raw):
    """备用：正则清理"""
    import re
    raw = re.sub(r'https?://[^\s]+', '', raw)
    raw = re.sub(r'#\S+', '', raw)
    raw = re.sub(r'@\S+', '', raw)
    raw = re.sub(r'[\d.]+[^一-鿿]*?[A-Za-z0-9]{2,10}:/[^一-鿿#]*', '', raw)
    raw = re.sub(r'复制此链接.*', '', raw)
    raw = re.sub(r'[\|｜]', '', raw)
    raw = re.sub(r'\s+', ' ', raw).strip()
    return raw or "未提取到有效文案"


def _get_key(key_name):
    db = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")
    try:
        return sqlite3.connect(db).execute(
            "SELECT value FROM config WHERE key=?", (key_name,)).fetchone()[0]
    except:
        return ""


def fail(msg):
    return {"title": msg[:50], "platform": "text", "description": msg, "extracted_text": msg}
