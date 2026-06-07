"""
数字人 V2 高清版 - SadTalker + 超分
"""
from humanModule import generateDigitalHuman as v1_generate
import subprocess, os


def generateDigitalHuman(
    audio_file: str = "",
    video_file: str = "",
    watermark: list = None,
    digital_auth: list = None,
    output_dir: str = None,
    model_version: str = "V2"
):
    """高清数字人：先生成再超分到 2K"""
    # 先用 V1 生成
    result = v1_generate(
        audio_file=audio_file, video_file=video_file,
        watermark=None,  # 超分后再加水印
        output_dir=output_dir
    )

    # 超分
    hd_output = result["output_file"].replace('.mp4', '_2k.mp4')
    subprocess.run([
        "ffmpeg", "-i", result["output_file"],
        "-vf", "scale=1920:3414:flags=lanczos",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-c:a", "copy", hd_output, "-y"
    ], capture_output=True, check=True)

    # 水印
    if watermark and len(watermark) > 0:
        wm_text = watermark[0] if isinstance(watermark, list) else watermark
        watermarked = hd_output.replace('.mp4', '_wm.mp4')
        from PIL import Image, ImageDraw, ImageFont
        wm = Image.new('RGBA', (300, 60), (0,0,0,0))
        d = ImageDraw.Draw(wm)
        try:
            f = ImageFont.truetype('/System/Library/Fonts/STHeiti Medium.ttc', size=28)
        except:
            f = ImageFont.load_default()
        d.text((10, 10), wm_text, fill=(255,255,255,100), font=f)
        wm_path = os.path.join(output_dir or '/tmp', "wm_hd.png")
        wm.save(wm_path)
        subprocess.run(["ffmpeg", "-i", hd_output, "-i", wm_path,
            "-filter_complex", "[0:v][1:v]overlay=W-w-10:H-h-10[outv]",
            "-map", "[outv]", "-map", "0:a", "-c:v", "libx264",
            "-preset", "fast", "-c:a", "copy", watermarked, "-y"],
            capture_output=True, check=True)
        return {"output_file": watermarked}

    return {"output_file": hd_output}
