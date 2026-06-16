"""
火山引擎 数字人 - 备份通道
走火山方舟 Open API，类似 aliyun S2V 的 upload→submit→poll→download 流程
作为阿里云万相的备份，单条视频失败时自动 failover

⚠️ 火山数字人 API endpoint 需在下面 HARDCODED_ENDPOINT 处填入实际值
   申请：https://www.volcengine.com/product/avatar
   文档：https://www.volcengine.com/docs/.../数字人
"""
import os
import json
import time
import uuid
import sqlite3
import requests
import logging
import subprocess
import glob

logger = logging.getLogger("volcengineDhModule")

# ⚠️ 部署时改成实际 API endpoint
HARDCODED_ENDPOINT = os.environ.get(
    "VOLC_AVATAR_ENDPOINT",
    "https://open.volcengineapi.com/api/v3/contents/avatar/video/generate"
)
HARDCODED_QUERY_ENDPOINT = os.environ.get(
    "VOLC_AVATAR_QUERY_ENDPOINT",
    "https://open.volcengineapi.com/api/v3/contents/avatar/video/task"
)
HARDCODED_UPLOAD_ENDPOINT = os.environ.get(
    "VOLC_AVATAR_UPLOAD_ENDPOINT",
    "https://open.volcengineapi.com/api/v3/contents/upload"
)


def _get_config(key_name: str) -> str:
    """读 AK/SK：先环境变量再 DB"""
    env = os.environ.get(key_name.upper())
    if env:
        return env
    db = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")
    try:
        conn = sqlite3.connect(db)
        conn.execute("PRAGMA busy_timeout = 3000")
        row = conn.execute(
            "SELECT value FROM config WHERE key=?", (key_name,)
        ).fetchone()
        conn.close()
        return row[0] if row else None
    except Exception as e:
        logger.warning(f"[volcengineDh] 读 {key_name} 失败: {e}")
        return None


def _upload_asset(file_path: str, kind: str, ak: str, sk: str) -> str:
    """上传素材到火山 TOS，返回公网 URL（24h 有效）"""
    with open(file_path, "rb") as f:
        resp = requests.post(
            HARDCODED_UPLOAD_ENDPOINT,
            headers={
                "Authorization": _sign_v4("POST", HARDCODED_UPLOAD_ENDPOINT, {}, ak, sk),
                "Content-Type": "application/octet-stream",
            },
            data=f,
            timeout=120,
        )
    resp.raise_for_status()
    data = resp.json()
    return data.get("Result", {}).get("Url") or data.get("data", {}).get("url")


def _sign_v4(method: str, url: str, body: dict, ak: str, sk: str) -> str:
    """⚠️ TODO: 用 volcengine-python-sdk 替换手写签名
    占位实现：直接返回 Bearer，真实签名需按火山 V4 协议生成"""
    return f"Bearer {ak}"


def _submit_task(image_url: str, audio_url: str, size: str, ak: str, sk: str) -> str:
    """提交数字人任务，返回 task_id"""
    payload = {
        "image_url": image_url,
        "audio_url": audio_url,
        "resolution": size,  # "720P" or "480P"
        "style": "speech",
    }
    resp = requests.post(
        HARDCODED_ENDPOINT,
        headers={
            "Authorization": _sign_v4("POST", HARDCODED_ENDPOINT, payload, ak, sk),
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    task_id = (
        data.get("Result", {}).get("TaskId")
        or data.get("data", {}).get("task_id")
        or data.get("task_id")
    )
    if not task_id:
        raise RuntimeError(f"提交任务失败，未拿到 task_id: {data}")
    return task_id


def _poll_task(task_id: str, ak: str, sk: str, timeout: int = 1500) -> dict:
    """轮询任务，超时 25 分钟（与 aliyun 节奏接近）"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = requests.get(
            f"{HARDCODED_QUERY_ENDPOINT}/{task_id}",
            headers={"Authorization": _sign_v4("GET", HARDCODED_QUERY_ENDPOINT, {}, ak, sk)},
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json().get("Result", resp.json().get("data", {}))
        status = data.get("Status") or data.get("status")
        if status in ("Succeeded", "Success", "SUCCEEDED"):
            return data
        if status in ("Failed", "FAIL"):
            raise RuntimeError(f"火山数字人任务失败: {data}")
        time.sleep(8)
    raise TimeoutError(f"火山数字人任务超时: {task_id}")


def _download_video(url: str, output_file: str):
    with requests.get(url, timeout=300, stream=True) as r:
        r.raise_for_status()
        with open(output_file, "wb") as f:
            for chunk in r.iter_content(8 * 1024 * 1024):
                f.write(chunk)


def _get_audio_duration(audio_path: str) -> float:
    """复制 humanModule 的实现，避免 import 循环"""
    try:
        probe = json.loads(
            subprocess.run(
                ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", audio_path],
                capture_output=True, text=True,
            ).stdout
        )
        return float(probe["format"]["duration"])
    except Exception:
        return 0


def generateVolcengineAvatar(
    audio_file: str = "",
    image_file: str = None,
    video_file: str = None,
    output_dir: str = None,
    size: str = "720P",
    **kwargs,
):
    """
    火山引擎数字人入口
    与 humanModule.generateDigitalHuman 同签名，可直接 dispatch
    """
    if not audio_file or not os.path.exists(audio_file):
        raise FileNotFoundError(f"音频不存在: {audio_file}")
    media = image_file or video_file
    if not media or not os.path.exists(media):
        raise FileNotFoundError(f"形象素材不存在: {media}")
    if not output_dir:
        output_dir = os.path.dirname(audio_file)
    os.makedirs(output_dir, exist_ok=True)

    ak = _get_config("volcengine_ak")
    sk = _get_config("volcengine_sk")
    if not ak or not sk:
        raise RuntimeError("请先在设置页面配置火山引擎 AK/SK（火山数字人需要 AccessKey）")

    duration = _get_audio_duration(audio_file)
    logger.info(f"[volcengineDh] 音频 {duration:.0f}s, 素材 {media}")

    # TODO: 真实环境需要用 volcengine SDK 签名 + 走 TOS 上传
    # 当前为骨架实现，需要用户填真实 endpoint 和签名逻辑
    raise NotImplementedError(
        "火山数字人 API 骨架已就绪，请到 volcengineDhModule.py 填入实际 endpoint 和签名逻辑。"
        "推荐：用 pip install volcengine 替换手写 _sign_v4。"
    )

    # 真实流程（占位）：
    # image_url = _upload_asset(media, "image", ak, sk)
    # audio_url = _upload_asset(audio_file, "audio", ak, sk)
    # task_id = _submit_task(image_url, audio_url, size, ak, sk)
    # result = _poll_task(task_id, ak, sk)
    # video_url = result.get("VideoUrl") or result.get("video_url")
    # output_file = os.path.join(output_dir, f"volc_dh_{task_id}.mp4")
    # _download_video(video_url, output_file)
    # return {"output_file": output_file, "task_id": task_id, "engine": "volcengine"}


def get_status():
    """检查火山数字人是否就绪（AK/SK 是否配置）"""
    ak = _get_config("volcengine_ak")
    sk = _get_config("volcengine_sk")
    return {
        "ready": bool(ak and sk),
        "ak_set": bool(ak),
        "sk_set": bool(sk),
    }
