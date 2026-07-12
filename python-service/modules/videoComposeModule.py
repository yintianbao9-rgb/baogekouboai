"""
视频合成 - 每条字幕独立 PNG + FFmpeg overlay 按时显示

⚠️ FFmpeg filter_complex 索引说明：
  inputs 列表中的 -i 参数按顺序分配 [0:v], [1:a], [2:v], ... 等标签。
  本模块采用显式索引追踪，避免因动态插入 inputs 导致标签混乱。
"""
import os
import json
import subprocess
import textwrap
import logging

logger = logging.getLogger("videoComposeModule")

from PIL import Image, ImageDraw, ImageFont

# R2-fix1 §1.7: 走共享路径解析器(优先 FFMPEG_PATH/FFPROBE_PATH,dev 才允许 PATH 回退)
from _ffmpeg_resolver import resolve_ffmpeg, resolve_ffprobe
_FFMPEG_BIN = resolve_ffmpeg() or "ffmpeg"
_FFPROBE_BIN = resolve_ffprobe() or "ffprobe"


def _get_font(size):
    for path in [
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
    ]:
        try:
            return ImageFont.truetype(path, size=size)
        except Exception:
            pass
    return ImageFont.load_default()


def compose(config: dict = None, **kwargs):
    if config is None:
        config = kwargs
    elif kwargs:
        config = {**config, **kwargs}

    w = config.get("width", 1080)
    h = config.get("height", 1920)
    fps = config.get("fps", 30)
    audio = config.get("audioFile")
    output = config.get("outputFile", "/tmp/compose_output.mp4")
    bgm = config.get("bgmFile")
    video = config.get("videoFile")
    bg_video = config.get("bgVideoFile", "")
    bg_color = _ffmpeg_color(config.get("bgColor", "#0a0a0a"))
    bg_blur = config.get("bgBlur", False)
    bg_blur_strength = config.get("bgBlurStrength", 8)
    voice_vol = config.get("voiceVol", 1.0)
    bgm_vol = config.get("bgmVol", 0.3)
    subtitles = config.get("subtitles", [])
    title_h1 = config.get("titleH1", "")
    title_h2 = config.get("titleH2", "")

    if not audio or not os.path.exists(audio):
        raise ValueError("audioFile 不能为空")

    probe = json.loads(
        subprocess.run(
            [_FFPROBE_BIN, "-v", "quiet", "-print_format", "json", "-show_format", audio],
            capture_output=True, text=True,
        ).stdout
    )
    duration = float(probe["format"]["duration"])

    out_dir = os.path.dirname(output) or "/tmp"
    os.makedirs(out_dir, exist_ok=True)

    title_font = _get_font(76)
    sub_font = _get_font(48)

    # ─── 逐字构建 filter graph，用显式索引追踪 ──────────
    inputs = []          # ['-i', path1, '-i', path2, ...]
    filter_parts = []     # 单独的 filter 字符串
    last_video = None    # 跟踪最后输出标签，如 '[vN]'
    input_count = 0

    # 索引计数器：每次 append 一个 -i，计数器 +1
    # 第 N 个 -i 对应输入流 [N:v] 或 [N:a]

    def add_input(path):
        nonlocal input_count
        idx = input_count
        inputs.extend(["-i", path])
        input_count += 1
        return idx  # 返回这个输入的索引

    def add_lavfi_input(source):
        nonlocal input_count
        idx = input_count
        inputs.extend(["-f", "lavfi", "-i", source])
        input_count += 1
        return idx

    # 背景层
    if bg_video and os.path.exists(bg_video):
        bg_idx = add_input(bg_video)
        if bg_blur:
            filter_parts.append(
                f"[{bg_idx}:v]boxblur={bg_blur_strength}:1,"
                f"scale={w}:{h}:force_original_aspect_ratio=increase,"
                f"crop={w}:{h},setsar=1[bg]"
            )
        else:
            filter_parts.append(
                f"[{bg_idx}:v]scale={w}:{h}:force_original_aspect_ratio=increase,"
                f"crop={w}:{h},setsar=1[bg]"
            )
        last_video = "[bg]"
        title_idx = add_input(_make_title_img(out_dir, w, h, title_h1, title_h2, title_font))
    elif video and os.path.exists(video):
        video_idx = add_input(video)
        filter_parts.append(
            f"[{video_idx}:v]scale={w}:{h}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h},setsar=1[bg]"
        )
        last_video = "[bg]"
        title_idx = add_input(_make_title_img(out_dir, w, h, title_h1, title_h2, title_font))
    else:
        bg_idx = add_lavfi_input(f"color=c={bg_color}:s={w}x{h}:d={duration+1}:r={fps}")
        last_video = f"[{bg_idx}:v]"
        title_idx = add_input(_make_title_img(out_dir, w, h, title_h1, title_h2, title_font))

    # 标题叠加
    filter_parts.append(f"{last_video}[{title_idx}:v]overlay=0:0[vtitle]")
    last_video = "[vtitle]"

    # 字幕层(第十章第11节:字幕渲染失败时降级,跳过该条)
    sub_w = w - 100
    valid_subtitles = 0
    for i, sub in enumerate(subtitles):
        text = sub.get("text", "").strip()
        if not text:
            continue
        st = sub.get("start", 0)
        ed = sub.get("end", duration)
        try:
            lines = textwrap.wrap(text, width=24)[:3]
            line_h = 56
            text_h = len(lines) * line_h + 10
            sub_img = Image.new("RGBA", (sub_w, text_h), (0, 0, 0, 0))
            sd = ImageDraw.Draw(sub_img)
            for j, line in enumerate(lines):
                sd.text((0, j * line_h), line, fill=(255, 255, 255, 255), font=sub_font)
            sub_path = os.path.join(out_dir, f"s{i:03d}.png")
            sub_img.save(sub_path)

            sub_idx = add_input(sub_path)
            x_pos = (w - sub_w) // 2
            y_pos = 1500
            out_label = f"[vs{i}]"
            filter_parts.append(
                f"{last_video}[{sub_idx}:v]"
                f"overlay={x_pos}:{y_pos}:enable='between(t,{st},{ed})'{out_label}"
            )
            last_video = out_label
            valid_subtitles += 1
        except Exception as e:
            # 单条字幕渲染失败,跳过(第十章第11节)
            logger.warning(f"[compose] 字幕 {i} 渲染失败,跳过: {e}")
            continue

    filter_parts.append(f"{last_video}format=yuv420p[outv]")

    # 音频(第十章第11节:BGM 失败时降级为无 BGM 版本)
    audio_idx = add_input(audio)
    bgm_used = False
    if bgm and os.path.exists(bgm):
        try:
            bgm_idx = add_input(bgm)
            filter_parts.append(f"[{bgm_idx}:a]aloop=loop=-1:size=2e+09,volume={bgm_vol}[bgma]")
            filter_parts.append(f"[bgma][{audio_idx}:a]amix=inputs=2:duration=first[outa]")
            bgm_used = True
        except Exception as e:
            logger.warning(f"[compose] BGM 处理失败,降级无 BGM: {e}")
            # 移除 BGM 相关的 filter 和 input
            filter_parts = [p for p in filter_parts if "[bgma]" not in p]
            inputs = inputs[:audio_idx * 2 + 2]
    if not bgm_used:
        filter_parts.append(f"[{audio_idx}:a]volume={voice_vol}[outa]")

    cmd = [
        _FFMPEG_BIN, "-y",
        *inputs,
        "-filter_complex", ";".join(filter_parts),
        "-map", "[outv]", "-map", "[outa]",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        "-shortest", output,
    ]
    logger.info(f"[compose] 输出: {output} (BGM={bgm_used}, 字幕={valid_subtitles})")
    try:
        subprocess.run(cmd, capture_output=True, check=True, timeout=600)
    except subprocess.CalledProcessError as e:
        # 整体合成失败,尝试最简版(无 BGM、无字幕、纯黑底)
        logger.error(f"[compose] 合成失败,降级最简版: {e.stderr[-300:]}")
        return _compose_minimal(audio, output, w, h, fps, voice_vol, title_h1, title_h2, title_font, out_dir)

    # 清理临时字幕 PNG
    for f in os.listdir(out_dir):
        if f.startswith("s") and f.endswith(".png"):
            try:
                os.remove(os.path.join(out_dir, f))
            except Exception:
                pass

    return {
        "outputFile": output,
        "duration": duration,
        "size": os.path.getsize(output),
        "bgm_used": bgm_used,
        "subtitles_used": valid_subtitles,
    }


def _compose_minimal(audio, output, w, h, fps, voice_vol,
                     title_h1, title_h2, title_font, out_dir):
    """第十章第11节:合成失败时降级,导出最简版(纯黑底 + 标题 + 音频)"""
    logger.warning(f"[compose] 降级:导出最简版(无 BGM/字幕)")
    out_dir = out_dir or "/tmp"
    title_path = _make_title_img(out_dir, w, h, title_h1, title_h2, title_font)
    cmd = [
        _FFMPEG_BIN, "-y",
        "-f", "lavfi", "-i", f"color=c=0x0a0a0a:s={w}x{h}:r={fps}",
        "-i", title_path, "-i", audio,
        "-filter_complex",
        f"[0:v][1:v]overlay=0:0[v];[2:a]volume={voice_vol}[a]",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        "-shortest", output,
    ]
    subprocess.run(cmd, capture_output=True, check=True, timeout=300)
    probe = json.loads(subprocess.run(
        [_FFPROBE_BIN, "-v", "quiet", "-print_format", "json", "-show_format", output],
        capture_output=True, text=True,
    ).stdout)
    return {
        "outputFile": output,
        "duration": float(probe["format"]["duration"]),
        "size": os.path.getsize(output),
        "fallback": "minimal",
        "warning": "原合成失败,已导出最简版",
    }


def _make_title_img(out_dir, w, h, title_h1, title_h2, font):
    """生成标题背景图"""
    title_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(title_img)
    if title_h1:
        d.text((60, 80), title_h1, fill=(255, 200, 50, 255), font=font)
    if title_h2:
        sub_font = _get_font(48)
        d.text((60, 180), title_h2, fill=(255, 255, 255, 180), font=sub_font)
    path = os.path.join(out_dir, "title_bg.png")
    title_img.save(path)
    return path


def _ffmpeg_color(value):
    """FFmpeg color source is more reliable with 0xRRGGBB than CSS #RRGGBB."""
    if not value:
        return "0x0a0a0a"
    text = str(value).strip()
    if text.startswith("#") and len(text) in (4, 7):
        if len(text) == 4:
            text = "#" + "".join(ch * 2 for ch in text[1:])
        return "0x" + text[1:]
    return text
