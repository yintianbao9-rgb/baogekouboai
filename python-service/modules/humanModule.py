"""
数字人 - 阿里云通义万相 Wan2.2-S2V（优先）/ SadTalker（回退）

长音频策略：预检测时长，>20s 自动切段（留缓冲），逐段生成后拼接。
拼接使用 libx264 重编码（而非 -c copy），保证唇形和音频严格同步。
"""
import requests
import json
import time
import os
import subprocess
import glob
import sqlite3
import logging
import uuid
import shlex
import math
import tempfile
import shutil

logger = logging.getLogger("humanModule")

DASHSCOPE_API = "https://dashscope.aliyuncs.com"
CLOUD_HOST = os.environ.get("QINGYU_CLOUD_HOST", "region-9.autodl.pro")
CLOUD_PORT = os.environ.get("QINGYU_CLOUD_PORT", "18527")
CLOUD_USER = os.environ.get("QINGYU_CLOUD_USER", "root")
CLOUD_KEY = os.path.expanduser(os.environ.get("QINGYU_CLOUD_KEY", "~/.ssh/qingyu_cloud_ed25519"))
CLOUD_PASSWORD = os.environ.get("QINGYU_CLOUD_PASSWORD")
CLOUD_PROJECT = os.environ.get("QINGYU_CLOUD_PROJECT", "/root/autodl-tmp/InfiniteTalk")
CLOUD_PYTHON = os.environ.get("QINGYU_CLOUD_PYTHON", "/root/autodl-tmp/envs/dh/bin/python")
CLOUD_MODELS = os.environ.get("QINGYU_CLOUD_MODELS", "/root/autodl-tmp/models")
CLOUD_WAN_CKPT = os.environ.get("QINGYU_CLOUD_WAN_CKPT", f"{CLOUD_MODELS}/Wan2.1-I2V-14B-480P")
CLOUD_IT_LORA = os.environ.get("QINGYU_CLOUD_IT_LORA", f"{CLOUD_MODELS}/InfiniteTalk/single/infinitetalk.safetensors")
CLOUD_WAV2VEC = os.environ.get("QINGYU_CLOUD_WAV2VEC", f"{CLOUD_MODELS}/chinese-wav2vec2-base")
CLOUD_SIZE = os.environ.get("QINGYU_CLOUD_SIZE", "infinitetalk-720")
LONGCAT_PROJECT = os.environ.get("QINGYU_LONGCAT_PROJECT", "/root/autodl-tmp/longcat-test/LongCat-Video")
LONGCAT_CHECKPOINT = os.environ.get("QINGYU_LONGCAT_CHECKPOINT", "./weights/LongCat-Video-Avatar-1.5")
LONGCAT_SEGMENT_SECONDS = 3.72
LONGCAT_SAFE_SEGMENT_SECONDS = float(os.environ.get("QINGYU_LONGCAT_SAFE_SEGMENT_SECONDS", "3.55"))
LONGCAT_MIN_SEGMENT_SECONDS = float(os.environ.get("QINGYU_LONGCAT_MIN_SEGMENT_SECONDS", "0.9"))


def _get_config(key_name=None):
    """读取配置：优先环境变量，再数据库"""
    if key_name is None or key_name in ("aliyun_api_key", "dashscope_api_key"):
        env_key = os.environ.get("ALIYUN_API_KEY") or os.environ.get("DASHSCOPE_API_KEY")
        if env_key:
            return env_key
        key_name = "aliyun_api_key"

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
        logger.warning(f"[humanModule] 读取配置失败: {e}")
        return None


def _upload_file(file_path, purpose, api_key):
    """上传文件到 DashScope，返回 OSS URL"""
    ext = os.path.splitext(file_path)[1] or ".bin"
    mime = {
        "audio": "audio/mpeg",
        "image": "image/png",
    }.get(purpose, "application/octet-stream")

    with open(file_path, "rb") as f:
        resp = requests.post(
            f"{DASHSCOPE_API}/api/v1/files",
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": (f"file{ext}", f, mime)},
            data={"purpose": purpose},
        )
    if resp.status_code != 200:
        raise RuntimeError(f"上传失败 HTTP {resp.status_code}: {resp.text[:200]}")

    file_id = resp.json()["data"]["uploaded_files"][0]["file_id"]

    detail = requests.get(
        f"{DASHSCOPE_API}/api/v1/files/{file_id}",
        headers={"Authorization": f"Bearer {api_key}"},
    )
    if detail.status_code != 200:
        raise RuntimeError(f"获取文件URL失败: {detail.text[:200]}")
    return detail.json()["data"]["url"]


def _get_audio_duration(audio_path):
    """获取音频时长（秒）"""
    try:
        import librosa
        import soundfile
        data, sr = librosa.load(audio_path, sr=16000, mono=True)
        return len(data) / sr
    except Exception:
        probe = json.loads(
            subprocess.run(
                ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", audio_path],
                capture_output=True, text=True,
            ).stdout
        )
        return float(probe["format"]["duration"])


def _compress_image(image_path, max_size=1500):
    """压缩图片到 max_size 以内"""
    from PIL import Image
    img = Image.open(image_path)
    w, h = img.size
    if max(w, h) <= max_size:
        return image_path
    ratio = max_size / max(w, h)
    new_w, new_h = int(w * ratio), int(h * ratio)
    img = img.resize((new_w, new_h), Image.LANCZOS)
    tmp = image_path.replace(".png", "_compressed.png")
    img.save(tmp, "PNG", optimize=True)
    logger.info(f"[humanModule] 图片压缩: {w}x{h} → {new_w}x{new_h}")
    return tmp


def _aliyun_s2v(audio_path, image_path, output_dir, resolution="720P"):
    """阿里云万相 S2V 数字人 — 自动切段 + 重编码拼接"""
    api_key = _get_config()
    if not api_key:
        raise RuntimeError("请先在设置页面配置阿里云 API Key（DashScope）")

    # 预处理：图片压缩
    image_path = _compress_image(image_path)

    # 检测音频时长
    total_secs = _get_audio_duration(audio_path)
    logger.info(f"[阿里万相] 音频时长: {total_secs:.0f}s")

    # 上传图片（只需一次）
    logger.info("[阿里万相] 上传图片...")
    image_url = _upload_file(image_path, "image", api_key)

    # 切段策略：每段 20s，留 2s 缓冲
    MAX_SEG = 20
    if total_secs <= MAX_SEG:
        segments = [(audio_path, 0, total_secs)]
        logger.info("[阿里万相] 时长 < 20s，无需切段")
    else:
        import librosa, soundfile
        data, sr = librosa.load(audio_path, sr=16000, mono=True)
        n_segs = int(total_secs / MAX_SEG) + 1
        logger.info(f"[阿里万相] 切分为 {n_segs} 段，每段 ≤{MAX_SEG}s")
        segments = []
        seg_samples = int(MAX_SEG * sr)
        for i in range(n_segs):
            start = i * seg_samples
            end = min((i + 1) * seg_samples, len(data))
            seg_audio = data[start:end]
            seg_path = os.path.join(output_dir, f"seg_{i}.wav")
            soundfile.write(seg_path, seg_audio, sr)
            segments.append((seg_path, i, len(seg_audio) / sr))

    # 逐段生成视频
    video_files = []
    for seg_path, idx, dur in segments:
        logger.info(f"[阿里万相] 段{idx+1}/{len(segments)} ({dur:.0f}s)...")
        audio_url = _upload_file(seg_path, "audio", api_key)

        resp = requests.post(
            f"{DASHSCOPE_API}/api/v1/services/aigc/image2video/video-synthesis/",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "X-DashScope-Async": "enable",
            },
            json={
                "model": "wan2.2-s2v",
                "input": {"image_url": image_url, "audio_url": audio_url},
                "parameters": {"style": "speech", "resolution": resolution},
            },
            timeout=30,
        )
        data = resp.json()
        if "output" not in data:
            raise RuntimeError(f"段{idx+1}提交失败: {data}")
        task_id = data["output"]["task_id"]

        # 轮询任务状态
        for j in range(60):
            time.sleep(10)
            chk = requests.get(
                f"{DASHSCOPE_API}/api/v1/tasks/{task_id}",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=15,
            )
            out = chk.json().get("output", {})
            status = out.get("task_status", "?")
            if status == "SUCCEEDED":
                video_url = out["results"]["video_url"]
                vf = os.path.join(output_dir, f"seg_{idx}.mp4")
                vr = requests.get(video_url, timeout=60)
                with open(vf, "wb") as f:
                    f.write(vr.content)
                video_files.append(vf)
                logger.info(f"  段{idx+1} ✅ {os.path.getsize(vf)/1024:.0f}KB")
                break
            elif status == "FAILED":
                raise RuntimeError(f"段{idx+1}失败: {out}")
            elif j % 3 == 0:
                logger.info(f"  [{status}]")
        else:
            raise RuntimeError(f"段{idx+1} 等待超时（60次轮询）")

    # 拼接：重编码拼接（确保音视频同步，不使用 -c copy）
    if len(video_files) == 1:
        output_file = video_files[0]
    else:
        concat_file = os.path.join(output_dir, "concat.txt")
        with open(concat_file, "w") as f:
            for vf in video_files:
                f.write(f"file '{vf}'\n")
        output_file = os.path.join(output_dir, "aliyun_dh.mp4")
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "concat", "-safe", "0",
                "-i", concat_file,
                "-c:v", "libx264", "-preset", "fast", "-crf", "22",
                "-c:a", "aac", "-b:a", "128k",
                output_file,
            ],
            capture_output=True,
            check=True,
        )
        logger.info(f"[阿里万相] 拼接完成: {os.path.getsize(output_file)/1024:.0f}KB")
        # 清理临时段文件
        for vf in video_files:
            try:
                os.remove(vf)
            except Exception:
                pass

    return output_file


def _infinitetalk(audio_path, image_path, video_path, output_dir, model_version):
    """InfiniteTalk 数字人（需 GPU，40GB+ VRAM）"""
    try:
        from infinitetalkModule import generateInfiniteTalk, ensure_ready, get_status
        status = get_status()
        if not status["gpu_available"]:
            raise RuntimeError(
                f"InfiniteTalk 需要 GPU，当前 VRAM={status['vram_gb']}GB，"
                "推荐 40GB+。请使用阿里云万相或 SadTalker。"
            )
        if not status["weights_present"]:
            ready = ensure_ready()
            if ready["status"] != "ready":
                raise RuntimeError(f"InfiniteTalk 初始化失败: {ready.get('reason', 'unknown')}")
        result = generateInfiniteTalk(
            audio_file=audio_path,
            image_file=image_path if image_path else None,
            video_file=video_path if video_path else None,
            output_dir=output_dir,
            model_version=model_version,
        )
        return result.get("output_file", result.get("output_file"))
    except ImportError as e:
        raise RuntimeError(
            f"InfiniteTalk 未安装: {e}。请运行: "
            "cd ~/InfiniteTalk && pip install -e ."
        )


def _run_checked(cmd, **kwargs):
    env = kwargs.pop("env", None)
    if isinstance(cmd, list) and cmd and "/" not in cmd[0]:
        resolved = shutil.which(cmd[0]) or shutil.which(
            cmd[0],
            path="/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        )
        if resolved:
            cmd = [resolved, *cmd[1:]]
    result = subprocess.run(cmd, capture_output=True, text=True, env=env, **kwargs)
    if result.returncode != 0:
        tail = (result.stderr + "\n" + result.stdout)[-2000:]
        raise RuntimeError(tail.strip() or f"命令失败: {' '.join(cmd)}")
    return result


def _cloud_password():
    return CLOUD_PASSWORD or _get_config("cloud_ssh_password")


def _cloud_auth_prefix():
    password = _cloud_password()
    if password:
        os.environ["SSHPASS"] = password
        return ["sshpass", "-e"]
    return []


def _cloud_ssh(remote_cmd):
    prefix = _cloud_auth_prefix()
    auth = (
        ["-o", "PreferredAuthentications=password", "-o", "PubkeyAuthentication=no"]
        if _cloud_password()
        else ["-i", CLOUD_KEY, "-o", "BatchMode=yes"]
    )
    return prefix + [
        "ssh",
        "-o", "StrictHostKeyChecking=no",
        *auth,
        "-p", str(CLOUD_PORT),
        f"{CLOUD_USER}@{CLOUD_HOST}",
        remote_cmd,
    ]


def _cloud_scp_to(local_path, remote_path):
    prefix = _cloud_auth_prefix()
    auth = (
        ["-o", "PreferredAuthentications=password", "-o", "PubkeyAuthentication=no"]
        if _cloud_password()
        else ["-i", CLOUD_KEY, "-o", "BatchMode=yes"]
    )
    _run_checked(prefix + [
        "scp",
        "-o", "StrictHostKeyChecking=no",
        *auth,
        "-P", str(CLOUD_PORT),
        local_path,
        f"{CLOUD_USER}@{CLOUD_HOST}:{remote_path}",
    ], timeout=600)


def _cloud_scp_from(remote_path, local_path):
    prefix = _cloud_auth_prefix()
    auth = (
        ["-o", "PreferredAuthentications=password", "-o", "PubkeyAuthentication=no"]
        if _cloud_password()
        else ["-i", CLOUD_KEY, "-o", "BatchMode=yes"]
    )
    _run_checked(prefix + [
        "scp",
        "-o", "StrictHostKeyChecking=no",
        *auth,
        "-P", str(CLOUD_PORT),
        f"{CLOUD_USER}@{CLOUD_HOST}:{remote_path}",
        local_path,
    ], timeout=600)


def _ensure_longcat_image(media_path, output_dir, aspect="vertical"):
    """LongCat ai2v 使用静态形象图。默认竖版 512x768，保留抖音口播比例并控制显存。"""
    frame_path = os.path.join(output_dir, f"longcat_source_{int(time.time())}.png")
    if aspect == "horizontal":
        vf = "scale=-2:512,crop='min(iw,768)':512,pad=768:512:(ow-iw)/2:(oh-ih)/2:black"
    else:
        vf = "scale=-2:768,crop=512:768,pad=512:768:(ow-iw)/2:(oh-ih)/2:black"

    cmd = ["ffmpeg", "-y"]
    if os.path.splitext(media_path)[1].lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        cmd += ["-ss", "1"]
    cmd += ["-i", media_path, "-frames:v", "1", "-vf", vf, frame_path]
    _run_checked(cmd, timeout=120)
    if not os.path.exists(frame_path):
        raise RuntimeError("视频素材抽帧失败，请上传清晰正面照片或短视频")
    return frame_path


def _split_longcat_audio_by_breath(audio_path, output_dir):
    """
    LongCat 单段稳定窗口约 3.72s。

    这里不按固定段数切，而是按音频静音/气口找切点：
    - 优先在 0.9s - 3.55s 内找最靠近上限的静音点
    - 没有明显静音才硬切到安全上限
    - 末尾过短时，能并入上一段就并入上一段
    """
    total_secs = _get_audio_duration(audio_path)
    if total_secs <= LONGCAT_SEGMENT_SECONDS:
        return [{
            "index": 0,
            "audio": audio_path,
            "duration": total_secs,
            "start": 0.0,
            "end": total_secs,
            "source": "original",
        }]

    import librosa
    import soundfile as sf

    y, sr = librosa.load(audio_path, sr=16000, mono=True)
    total_samples = len(y)
    safe_samples = int(LONGCAT_SAFE_SEGMENT_SECONDS * sr)
    min_samples = int(LONGCAT_MIN_SEGMENT_SECONDS * sr)

    non_silent = librosa.effects.split(
        y,
        top_db=32,
        frame_length=1024,
        hop_length=256,
    )
    breath_points = []
    last_end = 0
    for start, end in non_silent:
        if start > last_end:
            breath_points.append((last_end + start) // 2)
        last_end = end
    if last_end < total_samples:
        breath_points.append((last_end + total_samples) // 2)

    cuts = [0]
    while total_samples - cuts[-1] > safe_samples:
        start = cuts[-1]
        low = start + min_samples
        high = min(start + safe_samples, total_samples)
        candidates = [p for p in breath_points if low <= p <= high]
        cut = max(candidates) if candidates else high
        if cut <= start:
            cut = high
        cuts.append(cut)
    cuts.append(total_samples)

    # 合并明显过短的尾巴，避免生成一个没有自然表情空间的孤立片段。
    if len(cuts) > 2 and cuts[-1] - cuts[-2] < min_samples:
        if cuts[-1] - cuts[-3] <= int(LONGCAT_SEGMENT_SECONDS * sr):
            cuts.pop(-2)

    seg_dir = os.path.join(output_dir, "longcat_audio_segments")
    os.makedirs(seg_dir, exist_ok=True)
    segments = []
    for i, (start, end) in enumerate(zip(cuts, cuts[1:])):
        seg_path = os.path.join(seg_dir, f"audio_{i:02d}.wav")
        sf.write(seg_path, y[start:end], sr)
        segments.append({
            "index": i,
            "audio": seg_path,
            "duration": (end - start) / sr,
            "start": start / sr,
            "end": end / sr,
            "source": "breath",
        })
    logger.info(
        "[LongCat] 按气口切分音频: %s -> %s 段, max=%.2fs",
        f"{total_secs:.2f}s",
        len(segments),
        max(s["duration"] for s in segments),
    )
    return segments


def _cloud_upload_job(local_dir, remote_job, members=None):
    """用一个 SSH 连接完成 mkdir + tar 解包，降低 AutoDL 密码登录频率限制。"""
    if members is None:
        members = ["source.png", "audio.mp3", "input.json"]
    prefix = _cloud_auth_prefix()
    auth = (
        ["-o", "PreferredAuthentications=password", "-o", "PubkeyAuthentication=no"]
        if _cloud_password()
        else ["-i", CLOUD_KEY, "-o", "BatchMode=yes"]
    )
    ssh_cmd = prefix + [
        "ssh",
        "-o", "StrictHostKeyChecking=no",
        *auth,
        "-p", str(CLOUD_PORT),
        f"{CLOUD_USER}@{CLOUD_HOST}",
        f"mkdir -p {shlex.quote(remote_job)} && tar -C {shlex.quote(remote_job)} -xf -",
    ]
    tar = subprocess.Popen(
        ["tar", "-C", local_dir, "-cf", "-", *members],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=False,
    )
    ssh = subprocess.Popen(ssh_cmd, stdin=tar.stdout, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=False)
    if tar.stdout:
        tar.stdout.close()
    ssh_out, ssh_err = ssh.communicate(timeout=600)
    tar_err = tar.stderr.read() if tar.stderr else b""
    tar.wait(timeout=30)
    if tar.returncode != 0 or ssh.returncode != 0:
        detail = (tar_err + b"\n" + ssh_out + b"\n" + ssh_err)[-3000:].decode("utf-8", "ignore")
        raise RuntimeError(detail.strip() or "上传 LongCat job 失败")


def _longcat_cloud_breath_segments(
    audio_segments,
    source_image,
    output_dir,
    quality="fast",
    inference_steps=None,
):
    """按气口分段跑 LongCat：每段单段生成，按原音频时长裁切后拼接。"""
    if inference_steps is None:
        inference_steps = 4 if quality == "fast" else 8

    job_id = f"longcat_breath_{int(time.time())}_{uuid.uuid4().hex[:8]}"
    remote_job = f"/root/autodl-tmp/qingyu_jobs/{job_id}"
    remote_output = f"{remote_job}/output.mp4"
    output_file = os.path.join(output_dir, f"{job_id}.mp4")

    with tempfile.TemporaryDirectory(prefix=f"{job_id}_") as local_job:
        shutil.copy2(source_image, os.path.join(local_job, "source.png"))
        manifest = []
        for seg in audio_segments:
            idx = int(seg["index"])
            audio_name = f"audio_{idx:02d}.wav"
            json_name = f"input_{idx:02d}.json"
            shutil.copy2(seg["audio"], os.path.join(local_job, audio_name))
            remote_audio = f"{remote_job}/{audio_name}"
            input_data = {
                "prompt": (
                    "A man faces the camera and speaks naturally in a vertical talking-head video, "
                    "clear lip sync, subtle facial expression, stable head movement."
                ),
                "cond_image": f"{remote_job}/source.png",
                "cond_audio": {"person1": remote_audio},
            }
            with open(os.path.join(local_job, json_name), "w", encoding="utf-8") as f:
                json.dump(input_data, f, ensure_ascii=False, indent=2)
            manifest.append({
                "index": idx,
                "audio": audio_name,
                "input": json_name,
                "duration": float(seg["duration"]),
            })
        with open(os.path.join(local_job, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
        _cloud_upload_job(local_job, remote_job, members=["."])

    wrapper = "_qingyu_longcat_wrapper.py"
    remote_script = f"""
set -e
export PATH=/root/miniconda3/bin:/usr/local/cuda-12.4/bin:$PATH
export PYTHONUNBUFFERED=1
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
cd {shlex.quote(LONGCAT_PROJECT)}
if [ -f /root/miniconda3/etc/profile.d/conda.sh ]; then
  . /root/miniconda3/etc/profile.d/conda.sh
  conda activate base
fi
cat > {shlex.quote(wrapper)} <<'PYEOF'
import torch
torch.set_default_dtype(torch.bfloat16)
import runpy
runpy.run_path('run_demo_avatar_single_audio_to_video.py', run_name='__main__')
PYEOF
python - <<'PYEOF'
import json, os, subprocess, shlex
remote_job = {json.dumps(remote_job)}
project = {json.dumps(LONGCAT_PROJECT)}
wrapper = {json.dumps(wrapper)}
checkpoint = {json.dumps(LONGCAT_CHECKPOINT)}
steps = {int(inference_steps)}
with open(os.path.join(remote_job, 'manifest.json'), encoding='utf-8') as f:
    manifest = json.load(f)
chunk_paths = []
for item in manifest:
    idx = int(item['index'])
    idx_s = "%02d" % idx
    out_dir = os.path.join(remote_job, "output_" + idx_s)
    os.makedirs(out_dir, exist_ok=True)
    cmd = [
        'torchrun', '--nproc_per_node=1', wrapper,
        '--context_parallel_size=1',
        '--checkpoint_dir=' + checkpoint,
        '--stage_1=ai2v',
        '--input_json=' + os.path.join(remote_job, item['input']),
        '--num_segments=1',
        '--num_inference_steps=' + str(steps),
        '--use_distill', '--model_type', 'avatar-v1.5', '--use_int8',
        '--output_dir=' + out_dir,
    ]
    with open(os.path.join(remote_job, 'run_' + idx_s + '.log'), 'w') as log:
        subprocess.run(cmd, cwd=project, stdout=log, stderr=subprocess.STDOUT, check=True)
    mp4s = []
    for root, _, files in os.walk(out_dir):
        for name in files:
            if name.endswith('.mp4'):
                path = os.path.join(root, name)
                mp4s.append((os.path.getsize(path), path))
    if not mp4s:
        raise RuntimeError('chunk ' + idx_s + ' no mp4 output')
    raw = sorted(mp4s, reverse=True)[0][1]
    chunk = os.path.join(remote_job, 'chunk_' + idx_s + '.mp4')
    audio = os.path.join(remote_job, item['audio'])
    trim_cmd = [
        'ffmpeg', '-y', '-v', 'error',
        '-i', raw, '-i', audio,
        '-t', "%.3f" % float(item['duration']),
        '-map', '0:v:0', '-map', '1:a:0',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '22',
        '-c:a', 'aac', '-b:a', '128k',
        '-shortest', chunk,
    ]
    subprocess.run(trim_cmd, check=True)
    chunk_paths.append(chunk)
with open(os.path.join(remote_job, 'concat.txt'), 'w', encoding='utf-8') as f:
    for path in chunk_paths:
        f.write("file '" + path.replace("'", "'\\\\''") + "'\\n")
subprocess.run([
    'ffmpeg', '-y', '-v', 'error',
    '-f', 'concat', '-safe', '0',
    '-i', os.path.join(remote_job, 'concat.txt'),
    '-c:v', 'libx264', '-preset', 'fast', '-crf', '22',
    '-c:a', 'aac', '-b:a', '128k',
    os.path.join(remote_job, 'output.mp4'),
], check=True)
PYEOF
test -f {shlex.quote(remote_output)}
"""
    _run_checked(_cloud_ssh(remote_script), timeout=21600)
    _cloud_scp_from(remote_output, output_file)
    return output_file


def _longcat_cloud(
    audio_path,
    media_path,
    output_dir,
    aspect="vertical",
    quality="fast",
    num_segments=None,
    inference_steps=None,
):
    """AutoDL LongCat-Video-Avatar 1.5：图片/视频首帧 + 音频 -> 数字人口播。"""
    if not _cloud_password() and not os.path.exists(CLOUD_KEY):
        raise RuntimeError(
            f"云端未配置 SSH 登录。请设置 QINGYU_CLOUD_PASSWORD 或配置 SSH key: {CLOUD_KEY}"
        )

    source_image = _ensure_longcat_image(media_path, output_dir, aspect=aspect)
    job_id = f"longcat_{int(time.time())}_{uuid.uuid4().hex[:8]}"
    remote_job = f"/root/autodl-tmp/qingyu_jobs/{job_id}"
    remote_image = f"{remote_job}/source.png"
    remote_audio = f"{remote_job}/audio.mp3"
    remote_json = f"{remote_job}/input.json"
    remote_output = f"{remote_job}/output.mp4"
    output_file = os.path.join(output_dir, f"{job_id}.mp4")

    total_secs = _get_audio_duration(audio_path)
    requested_num_segments = num_segments
    if num_segments is None:
        num_segments = max(1, math.ceil(total_secs / LONGCAT_SEGMENT_SECONDS))
    if inference_steps is None:
        inference_steps = 4 if quality == "fast" else 8

    _run_checked(_cloud_ssh(
        " && ".join([
            f"test -d {shlex.quote(LONGCAT_PROJECT)}",
            f"test -d {shlex.quote(os.path.join(LONGCAT_PROJECT, 'weights/LongCat-Video-Avatar-1.5'))}",
            "test -x /root/miniconda3/bin/torchrun",
        ])
    ), timeout=60)

    if requested_num_segments is None and total_secs > LONGCAT_SEGMENT_SECONDS:
        audio_segments = _split_longcat_audio_by_breath(audio_path, output_dir)
        return _longcat_cloud_breath_segments(
            audio_segments,
            source_image,
            output_dir,
            quality=quality,
            inference_steps=inference_steps,
        )

    input_data = {
        "prompt": (
            "A man faces the camera and speaks naturally in a vertical talking-head video, "
            "clear lip sync, subtle facial expression, stable head movement."
        ),
        "cond_image": remote_image,
        "cond_audio": {"person1": remote_audio},
    }
    with tempfile.TemporaryDirectory(prefix=f"{job_id}_") as local_job:
        import shutil
        shutil.copy2(source_image, os.path.join(local_job, "source.png"))
        shutil.copy2(audio_path, os.path.join(local_job, "audio.mp3"))
        with open(os.path.join(local_job, "input.json"), "w", encoding="utf-8") as f:
            json.dump(input_data, f, ensure_ascii=False, indent=2)
        _cloud_upload_job(local_job, remote_job)

    wrapper = "_qingyu_longcat_wrapper.py"
    output_dir_remote = f"{remote_job}/output"
    remote_script = f"""
set -e
export PATH=/root/miniconda3/bin:/usr/local/cuda-12.4/bin:$PATH
export PYTHONUNBUFFERED=1
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
cd {shlex.quote(LONGCAT_PROJECT)}
if [ -f /root/miniconda3/etc/profile.d/conda.sh ]; then
  . /root/miniconda3/etc/profile.d/conda.sh
  conda activate base
fi
cat > {shlex.quote(wrapper)} <<'PYEOF'
import torch
torch.set_default_dtype(torch.bfloat16)
import runpy
runpy.run_path('run_demo_avatar_single_audio_to_video.py', run_name='__main__')
PYEOF
mkdir -p {shlex.quote(output_dir_remote)}
torchrun --nproc_per_node=1 {shlex.quote(wrapper)} \\
  --context_parallel_size=1 \\
  --checkpoint_dir={shlex.quote(LONGCAT_CHECKPOINT)} \\
  --stage_1=ai2v \\
  --input_json={shlex.quote(remote_json)} \\
  --num_segments={int(num_segments)} \\
  --num_inference_steps={int(inference_steps)} \\
  --use_distill --model_type avatar-v1.5 --use_int8 \\
  --output_dir={shlex.quote(output_dir_remote)}
OUT=$(find {shlex.quote(output_dir_remote)} -type f -name '*.mp4' -printf '%s %p\\n' | sort -nr | head -1 | cut -d' ' -f2-)
test -n "$OUT"
cp "$OUT" {shlex.quote(remote_output)}
test -f {shlex.quote(remote_output)}
"""
    _run_checked(_cloud_ssh(remote_script), timeout=7200)
    _cloud_scp_from(remote_output, output_file)

    return output_file


def _cloud_gpu(audio_path, media_path, output_dir, model_version="cloud_gpu"):
    """云端 GPU 口播生成：上传素材 → SSH 执行 → 下载结果。"""
    if not os.path.exists(CLOUD_KEY):
        raise RuntimeError(
            f"云端 SSH key 不存在: {CLOUD_KEY}。请先配置密钥登录，避免在代码里保存密码。"
        )

    job_id = f"qingyu_{int(time.time())}_{uuid.uuid4().hex[:8]}"
    remote_job = f"/root/autodl-tmp/qingyu_jobs/{job_id}"
    media_ext = os.path.splitext(media_path)[1] or ".png"
    audio_ext = os.path.splitext(audio_path)[1] or ".wav"
    remote_media = f"{remote_job}/source{media_ext}"
    remote_audio = f"{remote_job}/audio{audio_ext}"
    remote_json = f"{remote_job}/input.json"
    remote_output = f"{remote_job}/output.mp4"
    output_file = os.path.join(output_dir, f"cloud_dh_{job_id}.mp4")

    _run_checked(_cloud_ssh(
        " && ".join([
            f"mkdir -p {shlex.quote(remote_job)}",
            f"test -f {shlex.quote(CLOUD_PROJECT + '/generate_infinitetalk.py')}",
            f"test -x {shlex.quote(CLOUD_PYTHON)}",
            f"test -f {shlex.quote(CLOUD_IT_LORA)}",
            f"test -d {shlex.quote(CLOUD_WAV2VEC)}",
        ])
    ), timeout=60)

    _cloud_scp_to(media_path, remote_media)
    _cloud_scp_to(audio_path, remote_audio)

    prompt = "A person is speaking naturally to camera with clear lip sync."
    input_data = {
        "prompt": prompt,
        "cond_video": remote_media,
        "cond_audio": {"person1": remote_audio},
    }
    local_json = os.path.join(output_dir, f"{job_id}.json")
    with open(local_json, "w", encoding="utf-8") as f:
        json.dump(input_data, f, ensure_ascii=False, indent=2)
    _cloud_scp_to(local_json, remote_json)

    remote_script = f"""
set -e
cd {shlex.quote(CLOUD_PROJECT)}
if [ ! -d {shlex.quote(CLOUD_WAN_CKPT)} ]; then
  echo "云端缺少 Wan 主模型目录: {CLOUD_WAN_CKPT}" >&2
  exit 42
fi
{shlex.quote(CLOUD_PYTHON)} generate_infinitetalk.py \\
  --task infinitetalk-14B \\
  --size {shlex.quote(CLOUD_SIZE)} \\
  --ckpt_dir {shlex.quote(CLOUD_WAN_CKPT)} \\
  --infinitetalk_dir {shlex.quote(CLOUD_IT_LORA)} \\
  --wav2vec_dir {shlex.quote(CLOUD_WAV2VEC)} \\
  --input_json {shlex.quote(remote_json)} \\
  --save_file {shlex.quote(remote_output)} \\
  --mode clip \\
  --sample_steps 8
test -f {shlex.quote(remote_output)}
"""
    _run_checked(_cloud_ssh(remote_script), timeout=7200)
    _cloud_scp_from(remote_output, output_file)

    try:
        os.remove(local_json)
    except Exception:
        pass

    return output_file


def _sadtalker(audio_path, image_path, output_dir):
    """
    SadTalker 本地回退

    注意：SadTalker 依赖 conda 环境 sadtalker，
    需提前安装并放在用户目录下。
    """
    import shutil

    SADTALKER_DIR = os.path.expanduser("~/SadTalker")
    safe_image = os.path.join(output_dir, "dh_source.png")
    shutil.copy2(image_path, safe_image)

    cmd = [
        "conda", "run", "-n", "sadtalker", "--cwd", SADTALKER_DIR,
        "python", "inference.py",
        "--driven_audio", audio_path,
        "--source_image", safe_image,
        "--result_dir", output_dir,
        "--cpu", "--preprocess", "crop", "--still",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    if result.returncode != 0:
        err = result.stderr + result.stdout
        if "can not detect the landmark" in err or "face" in err.lower() and "landmark" in err.lower():
            raise RuntimeError(
                "人脸检测失败，请上传一张清晰、正面的单人照片（非示意图/截图/思维导图）"
            )
        raise RuntimeError(f"SadTalker 失败: {err[-500:]}")

    mp4s = sorted(
        glob.glob(f"{output_dir}/**/*.mp4", recursive=True),
        key=os.path.getmtime,
        reverse=True,
    )
    if not mp4s:
        raise RuntimeError("SadTalker 未生成输出文件")
    return mp4s[0]


def generateDigitalHuman(
    audio_file: str = "",
    video_file: str = "",
    watermark: list = None,
    digital_auth: list = None,
    output_dir: str = None,
    model_version: str = "V1",
    script_text: str = "",
    avatar_id: str = "",
    voice_id: str = "",
    title: str = "",
    aspect_ratio: str = "9:16",
    user_id: str = None,
):
    """照片 + 音频 → 数字人视频。

    HeyGen 商业主线（model_version='heygen'）不需要本地音频/图片，
    走 heygenProviderModule.generate_digital_human_job。
    """
    if not audio_file or not os.path.exists(audio_file):
        raise FileNotFoundError(f"音频文件不存在: {audio_file}")
    if not output_dir:
        output_dir = os.path.dirname(audio_file)
    os.makedirs(output_dir, exist_ok=True)

    # 选择形象图片
    image = video_file
    if not image or not os.path.exists(image):
        examples = sorted(
            glob.glob(os.path.expanduser("~/SadTalker/examples/source_image/*.png"))
        )
        image = examples[0] if examples else None
    if not image:
        raise RuntimeError(
            "没有可用的数字人图片，请在数字人页面选择或上传照片"
        )

    logger.info(f"[数字人] audio={audio_file} image={image} engine={model_version}")

    if model_version == "longcat_cloud":
        logger.info("[数字人] LongCat 云端生成")
        result = _longcat_cloud(audio_file, image, output_dir)
    elif model_version == "cloud_gpu":
        logger.info("[数字人] 云端 GPU 生成")
        result = _cloud_gpu(audio_file, image, output_dir, model_version)
    elif model_version in ("infinitetalk-480", "infinitetalk-720"):
        logger.info(f"[数字人] InfiniteTalk ({model_version})")
        result = _infinitetalk(audio_file, image, video_file, output_dir, model_version)
    elif model_version == "sadtalker":
        logger.info("[数字人] SadTalker 本地渲染")
        result = _sadtalker(audio_file, image, output_dir)
    elif model_version == "volcengine_dh":
        logger.info("[数字人] 火山引擎数字人")
        from volcengineDhModule import generateVolcengineAvatar
        return generateVolcengineAvatar(
            audio_file=audio_file,
            image_file=image if image else None,
            video_file=video_file if video_file else None,
            output_dir=output_dir,
            size="720P",
        )
    elif model_version == "heygen":
        # HeyGen 商业主线：参数里 avatar_id / voice_id / script_text 直接走 kwargs；
        # 这里走 heygenProviderModule（apiQueueModule 也走同一入口）。HeyGen 不需要本地音频/图片。
        logger.info("[数字人] HeyGen 商业主线")
        from heygenProviderModule import generate_digital_human_job
        return generate_digital_human_job(
            script_text=script_text,
            avatar_id=avatar_id,
            voice_id=voice_id,
            output_dir=output_dir,
            title=title or "HeyGen数字人口播",
            aspect_ratio=aspect_ratio or "9:16",
            user_id=user_id,
        )
    else:
        api_key = _get_config()
        if not api_key:
            logger.warning("[数字人] 阿里云 Key 未配，回退 SadTalker")
            result = _sadtalker(audio_file, image, output_dir)
        else:
            resolution = "480P" if model_version == "aliyun480" else "720P"
            logger.info(f"[数字人] 阿里云万相 S2V ({resolution})")
            result = _aliyun_s2v(audio_file, image, output_dir, resolution)

    logger.info(f"[数字人] 完成: {result}")
    return {"output_file": result}
