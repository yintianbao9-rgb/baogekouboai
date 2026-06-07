"""
数字人 - 阿里云通义万相 Wan2.2-S2V（优先）/ SadTalker（回退）
"""
import requests, json, time, os, subprocess, glob, sqlite3

DASHSCOPE_API = "https://dashscope.aliyuncs.com"


def _get_config(key_name):
    # 优先环境变量
    env_key = os.environ.get("ALIYUN_API_KEY")
    if env_key:
        return env_key
    # 其次数据库
    db = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")
    try:
        conn = sqlite3.connect(db)
        conn.execute("PRAGMA busy_timeout = 3000")
        row = conn.execute("SELECT value FROM config WHERE key=?", (key_name,)).fetchone()
        conn.close()
        return row[0] if row else None
    except Exception as e:
        print(f"[humanModule] 读取配置失败: {e}")
        return None


def _upload_file(file_path, purpose, api_key):
    """上传文件到 DashScope，返回 OSS URL"""
    ext = os.path.splitext(file_path)[1] or ".bin"
    mime = {"audio": "audio/mpeg", "image": "image/png"}.get(purpose, "application/octet-stream")

    with open(file_path, "rb") as f:
        resp = requests.post(
            f"{DASHSCOPE_API}/api/v1/files",
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": (f"file{ext}", f, mime)},
            data={"purpose": purpose}
        )
    if resp.status_code != 200:
        raise RuntimeError(f"上传失败: {resp.text[:200]}")

    file_id = resp.json()["data"]["uploaded_files"][0]["file_id"]

    # 获取 OSS URL
    detail = requests.get(
        f"{DASHSCOPE_API}/api/v1/files/{file_id}",
        headers={"Authorization": f"Bearer {api_key}"}
    )
    if detail.status_code != 200:
        raise RuntimeError(f"获取文件URL失败: {detail.text[:200]}")
    return detail.json()["data"]["url"]


def _aliyun_s2v(audio_path, image_path, output_dir, resolution="720P"):
    """阿里云万相 S2V 数字人"""
    api_key = _get_config("aliyun_api_key")
    if not api_key:
        raise RuntimeError("请先设置阿里云 API Key")

    print(f"[阿里万相] 上传文件 ({resolution})...")
    audio_url = _upload_file(audio_path, "audio", api_key)
    image_url = _upload_file(image_path, "image", api_key)

    print("[阿里万相] 提交任务...")
    resp = requests.post(
        f"{DASHSCOPE_API}/api/v1/services/aigc/image2video/video-synthesis/",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "X-DashScope-Async": "enable"
        },
        json={
            "model": "wan2.2-s2v",
            "input": {"image_url": image_url, "audio_url": audio_url},
            "parameters": {"style": "speech", "resolution": resolution}
        },
        timeout=30
    )
    data = resp.json()
    if "output" not in data:
        raise RuntimeError(f"提交失败: {data}")

    task_id = data["output"]["task_id"]
    print(f"[阿里万相] task_id: {task_id}")

    # 轮询
    for i in range(60):
        time.sleep(15)
        chk = requests.get(
            f"{DASHSCOPE_API}/api/v1/tasks/{task_id}",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=15
        )
        out = chk.json().get("output", {})
        status = out.get("task_status", "?")
        if i % 2 == 0:
            print(f"  [{status}]")

        if status == "SUCCEEDED":
            video_url = out["results"]["video_url"]
            output_file = os.path.join(output_dir, f"aliyun_dh_{task_id}.mp4")
            vresp = requests.get(video_url, timeout=60)
            with open(output_file, "wb") as f:
                f.write(vresp.content)
            print(f"[阿里万相] ✅ {output_file} ({os.path.getsize(output_file)/1024:.0f}KB)")
            return output_file
        elif status == "FAILED":
            raise RuntimeError(f"生成失败: {out}")

    raise RuntimeError("生成超时（15分钟）")


def _sadtalker(audio_path, image_path, output_dir):
    """SadTalker 本地回退"""
    SADTALKER_DIR = os.path.expanduser("~/SadTalker")
    image = image_path
    if not image or not os.path.exists(image):
        examples = sorted(glob.glob(os.path.join(SADTALKER_DIR, "examples/source_image/*.png")))
        image = examples[0] if examples else None
    if not image:
        raise RuntimeError("没有可用的数字人图片")

    cmd = [
        "conda", "run", "-n", "sadtalker", "--cwd", SADTALKER_DIR,
        "python", "inference.py",
        "--driven_audio", audio_path,
        "--source_image", image,
        "--result_dir", output_dir,
        "--cpu", "--preprocess", "full", "--enhancer", "gfpgan"
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    if result.returncode != 0:
        raise RuntimeError(f"SadTalker 失败: {result.stderr[-300:]}")
    mp4s = sorted(glob.glob(f"{output_dir}/**/*.mp4", recursive=True),
                  key=os.path.getmtime, reverse=True)
    return mp4s[0] if mp4s else None


def generateDigitalHuman(
    audio_file: str = "",
    video_file: str = "",
    watermark: list = None,
    digital_auth: list = None,
    output_dir: str = None,
    model_version: str = "V1"
):
    """照片 + 音频 → 数字人视频"""
    if not audio_file or not os.path.exists(audio_file):
        raise FileNotFoundError(f"音频文件不存在: {audio_file}")
    if not output_dir:
        output_dir = os.path.dirname(audio_file)
    os.makedirs(output_dir, exist_ok=True)

    # 图片
    image = video_file
    if not image or not os.path.exists(image):
        examples = sorted(glob.glob(os.path.expanduser("~/SadTalker/examples/source_image/*.png")))
        image = examples[0] if examples else None
    if not image:
        raise RuntimeError("没有可用的数字人图片")

    # 按引擎选择
    if model_version == "sadtalker":
        print("[数字人] SadTalker 本地渲染")
        result = _sadtalker(audio_file, image, output_dir)
    else:
        api_key = _get_config("aliyun_api_key")
        if not api_key:
            print("[数字人] 阿里云 Key 未配，回退 SadTalker")
            result = _sadtalker(audio_file, image, output_dir)
        else:
            # 阿里云万相：按分辨率
            resolution = "480P" if model_version == "aliyun480" else "720P"
            print(f"[数字人] 阿里云万相 S2V ({resolution})")
            result = _aliyun_s2v(audio_file, image, output_dir, resolution)

    return {"output_file": result}
