"""
LLM 文案生成 - 火山引擎豆包 / OpenAI 兼容
"""
import requests, os, json, sqlite3


def _get_config():
    """从数据库读取 LLM 配置"""
    db = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")
    conn = sqlite3.connect(db)
    rows = conn.execute("SELECT key, value FROM config WHERE category IN ('llm','huoshan')").fetchall()
    conn.close()
    cfg = {r[0]: r[1] for r in rows}

    # 优先火山引擎
    if cfg.get("huoshan_api_key"):
        return {
            "type": "huoshan",
            "key": cfg["huoshan_api_key"],
            "model": "doubao-seed-2-0-pro-260215",
            "url": "https://ark.cn-beijing.volces.com/api/v3/responses"
        }
    # 其次 OpenAI 兼容
    if cfg.get("llm_api_key"):
        return {
            "type": "openai",
            "key": cfg["llm_api_key"],
            "model": cfg.get("llm_model", "deepseek-chat"),
            "url": cfg.get("llm_base_url", "https://api.deepseek.com/v1") + "/chat/completions"
        }
    return None


def sendMessage(prompt: str, system: str = ""):
    """生成文案"""
    cfg = _get_config()
    if not cfg:
        return "[错误] 请先在设置页面配置 LLM API Key"

    if cfg["type"] == "huoshan":
        return _huoshan(prompt, system, cfg)
    else:
        return _openai(prompt, system, cfg)


def _huoshan(prompt, system, cfg):
    content = []
    if system:
        content.append({"type": "input_text", "text": system})
    content.append({"type": "input_text", "text": prompt})

    resp = requests.post(cfg["url"], headers={
        "Authorization": f"Bearer {cfg['key']}",
        "Content-Type": "application/json"
    }, json={
        "model": cfg["model"],
        "input": [{"role": "user", "content": content}]
    }, timeout=60)

    data = resp.json()
    for o in data.get("output", []):
        if o["type"] == "message":
            return o["content"][0]["text"]
    return f"[错误] {data}"


def _openai(prompt, system, cfg):
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    resp = requests.post(cfg["url"], headers={
        "Authorization": f"Bearer {cfg['key']}",
        "Content-Type": "application/json"
    }, json={
        "model": cfg["model"],
        "messages": messages
    }, timeout=60)

    data = resp.json()
    if "choices" in data:
        return data["choices"][0]["message"]["content"]
    return f"[错误] {data.get('error', data)}"
