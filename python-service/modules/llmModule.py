"""
LLM 文案生成 - 火山引擎豆包 / OpenAI 兼容

支持流式输出（streaming=True 时通过回调逐字返回）。
"""
import os
import json
import sqlite3
import requests
import logging

logger = logging.getLogger("llmModule")

# ─── 配置读取 ───────────────────────────────────────
def _get_config():
    db = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")
    conn = sqlite3.connect(db)
    rows = conn.execute(
        "SELECT key, value FROM config WHERE category IN ('llm','huoshan')"
    ).fetchall()
    conn.close()
    cfg = {r[0]: r[1] for r in rows}

    # 优先火山引擎
    if cfg.get("huoshan_api_key"):
        return {
            "type": "huoshan",
            "key": cfg["huoshan_api_key"],
            "model": "doubao-seed-2-0-pro-260215",
            "url": "https://ark.cn-beijing.volces.com/api/v3/responses",
        }
    # OpenAI 兼容
    if cfg.get("llm_api_key"):
        return {
            "type": "openai",
            "key": cfg["llm_api_key"],
            "model": cfg.get("llm_model", "deepseek-chat"),
            "url": cfg.get("llm_base_url", "https://api.deepseek.com/v1") + "/chat/completions",
        }
    return None


def sendMessage(prompt: str, system: str = ""):
    """生成文案（同步）"""
    cfg = _get_config()
    if not cfg:
        return "[错误] 请先在设置页面配置 LLM API Key"

    if cfg["type"] == "huoshan":
        return _huoshan(prompt, system, cfg)
    else:
        return _openai(prompt, system, cfg)


def sendMessageStream(prompt: str, system: str = "", on_chunk=None):
    """
    流式生成文案

    参数:
        on_chunk: 回调函数，每收到一个字/词就调用一次
                   回调签名: on_chunk(text: str) -> None
    """
    cfg = _get_config()
    if not cfg:
        return "[错误] 请先在设置页面配置 LLM API Key"

    if cfg["type"] == "huoshan":
        return _huoshan_stream(prompt, system, cfg, on_chunk)
    else:
        return _openai_stream(prompt, system, cfg, on_chunk)


# ─── 火山引擎 ───────────────────────────────────────
def _huoshan(prompt, system, cfg):
    content = []
    if system:
        content.append({"type": "input_text", "text": system})
    content.append({"type": "input_text", "text": prompt})

    resp = requests.post(
        cfg["url"],
        headers={
            "Authorization": f"Bearer {cfg['key']}",
            "Content-Type": "application/json",
        },
        json={"model": cfg["model"], "input": [{"role": "user", "content": content}]},
        timeout=120,
    )
    data = resp.json()
    for o in data.get("output", []):
        if o["type"] == "message":
            return o["content"][0]["text"]
    return f"[错误] {data}"


def _huoshan_stream(prompt, system, cfg, on_chunk):
    content = []
    if system:
        content.append({"type": "input_text", "text": system})
    content.append({"type": "input_text", "text": prompt})

    with requests.post(
        cfg["url"],
        headers={
            "Authorization": f"Bearer {cfg['key']}",
            "Content-Type": "application/json",
        },
        json={"model": cfg["model"], "input": [{"role": "user", "content": content}]},
        stream=True,
        timeout=120,
    ) as resp:
        for line in resp.iter_lines():
            if not line:
                continue
            if line.startswith(b"data:"):
                raw = line[5:].strip()
                if raw == b"[DONE]":
                    break
                try:
                    d = json.loads(raw)
                    for o in d.get("output", []):
                        if o["type"] == "message":
                            for c in o.get("content", []):
                                if c["type"] == "output_text":
                                    on_chunk(c.get("text", ""))
                except Exception:
                    pass
    return ""


# ─── OpenAI 兼容 ────────────────────────────────────
def _openai(prompt, system, cfg):
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    resp = requests.post(
        cfg["url"],
        headers={
            "Authorization": f"Bearer {cfg['key']}",
            "Content-Type": "application/json",
        },
        json={"model": cfg["model"], "messages": messages},
        timeout=120,
    )
    data = resp.json()
    if "choices" in data:
        return data["choices"][0]["message"]["content"]
    return f"[错误] {data.get('error', data)}"


def _openai_stream(prompt, system, cfg, on_chunk):
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    with requests.post(
        cfg["url"],
        headers={
            "Authorization": f"Bearer {cfg['key']}",
            "Content-Type": "application/json",
        },
        json={"model": cfg["model"], "messages": messages, "stream": True},
        stream=True,
        timeout=120,
    ) as resp:
        for line in resp.iter_lines():
            if not line:
                continue
            if line.startswith(b"data:"):
                raw = line[5:].strip()
                if raw == b"[DONE]":
                    break
                try:
                    d = json.loads(raw)
                    delta = d.get("choices", [{}])[0].get("delta", {})
                    if delta.get("content"):
                        on_chunk(delta["content"])
                except Exception:
                    pass
    return ""
