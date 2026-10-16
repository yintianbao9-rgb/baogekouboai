"""
视频合成 - 每条字幕独立 PNG + FFmpeg overlay 按时显示

⚠️ FFmpeg filter_complex 索引说明：
  inputs 列表中的 -i 参数按顺序分配 [0:v], [1:a], [2:v], ... 等标签。
  本模块采用显式索引追踪，避免因动态插入 inputs 导致标签混乱。
"""
import os
import json
import subprocess
import logging
import time

logger = logging.getLogger("videoComposeModule")

from PIL import Image, ImageColor, ImageDraw, ImageFont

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
    subtitle_style = config.get("subtitleStyle") or {}
    # 发布标题不是画面标题。只有显式开启时才烧录，避免旧字段或并发任务
    # 把标题意外压到数字人额头上。
    burn_title = bool(config.get("burnTitle", False))
    title_h1 = config.get("titleH1", "") if burn_title else ""
    title_h2 = config.get("titleH2", "") if burn_title else ""

    if not audio or not os.path.exists(audio):
        raise ValueError("audioFile 不能为空")

    probe = json.loads(
        subprocess.run(
            [_FFPROBE_BIN, "-v", "quiet", "-print_format", "json", "-show_format", audio],
            capture_output=True, text=True,
        ).stdout
    )
    duration = float(probe["format"]["duration"])

    if video and os.path.exists(video):
        video_duration = _media_duration(video)
        delta = abs(video_duration - duration)
        # 数字人口型必须来自同一条文案/音频。延长最后一帧只能让文件等长，
        # 不能修复口型，所以直接拦截并要求重新生成。
        if delta > 0.75:
            raise ValueError(
                f"数字人视频与配音时长不一致：视频 {video_duration:.2f}s，"
                f"配音 {duration:.2f}s（相差 {delta:.2f}s）。"
                "请用当前口播文案重新生成数字人视频后再合成。"
            )

    out_dir = os.path.dirname(output) or "/tmp"
    os.makedirs(out_dir, exist_ok=True)

    title_font = _get_font(76)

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
            f"crop={w}:{h},trim=duration={duration:.3f},setpts=PTS-STARTPTS,setsar=1[bg]"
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
    valid_subtitles = 0
    for i, sub in enumerate(subtitles):
        text = sub.get("text", "").strip()
        if not text:
            continue
        st = sub.get("start", 0)
        ed = sub.get("end", duration)
        try:
            sub_path, text_h = _make_subtitle_img(
                out_dir, w, text, subtitle_style, i
            )

            sub_idx = add_input(sub_path)
            position = subtitle_style.get("position", "bottom")
            if position == "center":
                y_pos = max(40, (h - text_h) // 2)
            else:
                # 竖屏口播的手部通常落在画面下 1/4。字幕放在 60% 高度，
                # 位于胸前安全区，避免遮住脸或手势。
                y_pos = min(int(h * 0.60), h - text_h - 180)
            out_label = f"[vs{i}]"
            filter_parts.append(
                f"{last_video}[{sub_idx}:v]"
                f"overlay=0:{y_pos}:enable='between(t,{st},{ed})'{out_label}"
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
        filter_parts.append(f"[{audio_idx}:a]atrim=duration={duration:.3f},asetpts=PTS-STARTPTS,volume={voice_vol}[outa]")

    cmd = [
        _FFMPEG_BIN, "-y",
        *inputs,
        "-filter_complex", ";".join(filter_parts),
        "-map", "[outv]", "-map", "[outa]",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        "-t", f"{duration:.3f}", output,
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


def _media_duration(path: str) -> float:
    """Read media duration once with a user-facing error when the input is bad."""
    result = subprocess.run(
        [_FFPROBE_BIN, "-v", "error", "-show_entries", "format=duration", "-of", "json", path],
        capture_output=True, text=True, check=False,
    )
    try:
        value = float(json.loads(result.stdout)["format"]["duration"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as e:
        raise ValueError(f"无法读取媒体时长: {os.path.basename(path)}") from e
    if value <= 0:
        raise ValueError(f"媒体时长无效: {os.path.basename(path)}")
    return value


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
    safe_width = max(120, w - 120)
    if title_h1:
        _draw_safe_title(
            d,
            str(title_h1),
            canvas_width=w,
            y=80,
            max_width=safe_width,
            initial_size=getattr(font, "size", 76),
            min_size=34,
            fill=(255, 200, 50, 255),
        )
    if title_h2:
        _draw_safe_title(
            d,
            str(title_h2),
            canvas_width=w,
            y=230,
            max_width=safe_width,
            initial_size=48,
            min_size=28,
            fill=(255, 255, 255, 180),
        )
    path = os.path.join(out_dir, f"title_bg_{time.time_ns()}.png")
    title_img.save(path)
    return path


def _make_subtitle_img(out_dir, width, text, style, index):
    """按选中样式生成位于竖屏安全区内的居中字幕图片。"""
    safe_width = max(120, width - 100)
    font_size = int(style.get("font_size") or 48)
    min_size = max(28, font_size - 20)
    clean_text = " ".join(str(text).split())
    subtitle_font = _get_font(font_size)
    lines = _wrap_text(ImageDraw.Draw(Image.new("RGBA", (1, 1))), clean_text, subtitle_font, safe_width)

    while len(lines) > 2 and font_size > min_size:
        font_size -= 2
        subtitle_font = _get_font(font_size)
        lines = _wrap_text(ImageDraw.Draw(Image.new("RGBA", (1, 1))), clean_text, subtitle_font, safe_width)

    lines = lines[:2]
    line_height = font_size + 12
    image_height = max(line_height + 12, len(lines) * line_height + 12)
    image = Image.new("RGBA", (width, image_height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    stroke_width = max(0, int(style.get("stroke_width") or 0))
    base_color = _parse_color(style.get("color"), (255, 255, 255, 255))
    stroke_color = _parse_color(style.get("stroke_color"), (0, 0, 0, 255))
    bg_color = style.get("bg_color")
    if bg_color:
        draw.rounded_rectangle(
            (35, 0, width - 35, image_height),
            radius=10,
            fill=_parse_color(bg_color, (0, 0, 0, 150)),
        )

    highlight_colors = _build_highlight_colors(clean_text, style.get("highlight_rules") or [])
    text_offset = 0
    for line_index, line in enumerate(lines):
        line_width = draw.textlength(line, font=subtitle_font)
        x = (width - line_width) / 2
        y = 6 + line_index * line_height
        for char in line:
            char_width = draw.textlength(char, font=subtitle_font)
            draw.text(
                (x, y),
                char,
                fill=highlight_colors.get(text_offset, base_color),
                font=subtitle_font,
                stroke_width=stroke_width,
                stroke_fill=stroke_color,
            )
            x += char_width
            text_offset += 1

    path = os.path.join(out_dir, f"s{index:03d}.png")
    image.save(path)
    return path, image_height


def _build_highlight_colors(text, rules):
    colors = {}
    for rule in rules:
        color = _parse_color(rule.get("color"), (255, 215, 0, 255))
        for keyword in rule.get("match_keywords") or []:
            start = 0
            while keyword:
                match = text.find(keyword, start)
                if match < 0:
                    break
                for index in range(match, match + len(keyword)):
                    colors[index] = color
                start = match + len(keyword)
    return colors


def _parse_color(value, fallback):
    if not value:
        return fallback
    try:
        return ImageColor.getcolor(str(value), "RGBA")
    except (TypeError, ValueError):
        return fallback


def _draw_safe_title(draw, text, canvas_width, y, max_width, initial_size, min_size, fill):
    """在画面安全区内居中绘制标题，必要时缩小并换成两行。"""
    clean_text = " ".join(text.split())
    if not clean_text:
        return

    for size in range(initial_size, min_size - 1, -2):
        title_font = _get_font(size)
        lines = _wrap_text(draw, clean_text, title_font, max_width)
        if len(lines) <= 2:
            line_height = size + 10
            for index, line in enumerate(lines):
                left, _, right, _ = draw.textbbox((0, 0), line, font=title_font)
                text_width = right - left
                draw.text(
                    ((canvas_width - text_width) / 2, y + index * line_height),
                    line,
                    fill=fill,
                    font=title_font,
                )
            return

    title_font = _get_font(min_size)
    lines = _wrap_text(draw, clean_text, title_font, max_width)[:2]
    if len(lines) == 2:
        while lines[1] and draw.textbbox((0, 0), lines[1] + "…", font=title_font)[2] > max_width:
            lines[1] = lines[1][:-1]
        lines[1] += "…"
    for index, line in enumerate(lines):
        left, _, right, _ = draw.textbbox((0, 0), line, font=title_font)
        draw.text(
            ((canvas_width - (right - left)) / 2, y + index * (min_size + 10)),
            line,
            fill=fill,
            font=title_font,
        )


def _wrap_text(draw, text, font, max_width):
    lines = []
    current = ""
    for char in text:
        candidate = current + char
        if current and draw.textbbox((0, 0), candidate, font=font)[2] > max_width:
            lines.append(current)
            current = char
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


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
