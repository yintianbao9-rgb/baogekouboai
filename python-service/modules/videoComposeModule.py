"""
视频合成 - 每条字幕独立小图 + FFmpeg 按时显示
"""
import subprocess, os, json, textwrap


def compose(config: dict):
    w = config.get("width", 1080)
    h = config.get("height", 1920)
    fps = config.get("fps", 30)
    audio = config.get("audioFile")
    output = config.get("outputFile", "/tmp/compose_output.mp4")
    bgm = config.get("bgmFile")
    video = config.get("videoFile")
    subtitles = config.get("subtitles", [])
    title_h1 = config.get("titleH1", "")
    title_h2 = config.get("titleH2", "")

    if not audio or not os.path.exists(audio):
        raise ValueError("audioFile 不能为空")

    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", audio],
        capture_output=True, text=True).stdout)
    duration = float(probe["format"]["duration"])

    out_dir = os.path.dirname(output)
    os.makedirs(out_dir, exist_ok=True)

    from PIL import Image, ImageDraw, ImageFont
    title_font = _get_font(76)
    sub_font = _get_font(48)

    # 标题背景层
    title_img = Image.new('RGBA', (w, h), (0,0,0,0))
    d = ImageDraw.Draw(title_img)
    if title_h1:
        d.text((60, 80), title_h1, fill=(255,200,50,255), font=title_font)
    if title_h2:
        d.text((60, 180), title_h2, fill=(255,255,255,180), font=sub_font)
    title_path = os.path.join(out_dir, "title_bg.png")
    title_img.save(title_path)

    # FFmpeg inputs
    inputs = []
    if video and os.path.exists(video):
        inputs += ["-i", video]
    else:
        inputs += ["-f", "lavfi", "-i",
                   f"color=c=#0a0a0a:s={w}x{h}:d={duration+1}:r={fps}"]
    inputs += ["-i", title_path]

    filters = [f"[0:v][1:v]overlay=0:0[v0]"]
    last_v = "v0"
    next_idx = 2

    # 每条字幕：只渲染文字区域小图
    sub_w = w - 100  # 字幕宽度
    for i, sub in enumerate(subtitles):
        text = sub.get("text", "").strip()
        if not text: continue
        st = sub.get("start", 0)
        ed = sub.get("end", duration)

        lines = textwrap.wrap(text, width=24)
        line_h = 56
        text_h = len(lines[:3]) * line_h + 10
        text_w = sub_w

        # 小图：仅字幕文字区域
        sub_img = Image.new('RGBA', (text_w, text_h), (0,0,0,0))
        sd = ImageDraw.Draw(sub_img)
        for j, line in enumerate(lines[:3]):
            sd.text((0, j*line_h), line, fill=(255,255,255,255), font=sub_font)

        sub_path = os.path.join(out_dir, f"s{i:03d}.png")
        sub_img.save(sub_path)
        inputs += ["-i", sub_path]

        # 字幕放在底部居中
        x_pos = (w - text_w) // 2
        y_pos = 1500

        filters.append(
            f"[{last_v}][{next_idx}:v]"
            f"overlay={x_pos}:{y_pos}:enable='between(t,{st},{ed})'"
            f"[v_sub{i}]"
        )
        last_v = f"v_sub{i}"
        next_idx += 1

    filters.append(f"[{last_v}]format=yuv420p[outv]")

    # 音频
    inputs += ["-i", audio]
    aidx = next_idx
    if bgm and os.path.exists(bgm):
        inputs += ["-i", bgm]
        bidx = aidx + 1
        filters.append(f"[{bidx}:a]aloop=loop=-1:size=2e+09,volume=0.35[bgma]")
        filters.append(f"[bgma][{aidx}:a]amix=inputs=2:duration=first[outa]")
    else:
        filters.append(f"[{aidx}:a]volume=1.0[outa]")

    cmd = [
        "ffmpeg", *inputs,
        "-filter_complex", ";".join(filters),
        "-map", "[outv]", "-map", "[outa]",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        "-shortest", output, "-y"
    ]

    subprocess.run(cmd, capture_output=True, check=True)

    # 清理
    for f in os.listdir(out_dir):
        if f.startswith("s") and f.endswith(".png"):
            try: os.remove(os.path.join(out_dir, f))
            except: pass

    return {"outputFile": output, "duration": duration, "size": os.path.getsize(output)}


def _get_font(size):
    from PIL import ImageFont
    for f in ['/System/Library/Fonts/STHeiti Medium.ttc',
              '/System/Library/Fonts/Hiragino Sans GB.ttc',
              '/System/Library/Fonts/Supplemental/Songti.ttc']:
        try: return ImageFont.truetype(f, size=size)
        except: pass
    return ImageFont.load_default()
