"""
数字人 V2 高清版 - SadTalker + 视频放大

⚠️ 注意：本模块使用 FFmpeg lanczos 放大，仅调整分辨率，不提升画质。
如需真实超分（画质增强），请安装 Real-ESRGAN 并替换下方的 upscale_lanczos 函数。
Real-ESRGAN 安装: pip install realesrgan && python -m basicsr.installer
"""
import subprocess
import os
import logging

logger = logging.getLogger("hdModule")

from humanModule import generateDigitalHuman as v1_generate


def generateDigitalHuman(
    audio_file: str = "",
    video_file: str = "",
    watermark: list = None,
    digital_auth: list = None,
    output_dir: str = None,
    model_version: str = "V2",
):
    """
    高清数字人流程：
    1. 先调用 V1 生成基础视频
    2. 放大到 1920×1920（lanczos）
    3. 可选添加水印

    真实超分替代方案（需安装 Real-ESRGAN）:
        from basicsr.archs.rrdbnet_arch import RRDBNet
        from realesrgan import RealESRGANer
        model = RealESRGANer(
            scale=2, model_path="path/to/RealESRGAN_x2.pth",
            model=RRDBNet(num_in_ch=3, num_out_ch=3, ...),
            tile=0, pre_pad=0
        )
        upscaled, _ = model.enhance(input_frame, outscale=2)
    """
    # Step 1: V1 生成
    logger.info("[HD] Step 1/3: 生成基础视频")
    result = v1_generate(
        audio_file=audio_file,
        video_file=video_file,
        watermark=None,
        output_dir=output_dir,
    )

    base_output = result["output_file"]
    if not os.path.exists(base_output):
        raise FileNotFoundError(f"V1 生成失败，未找到输出文件: {base_output}")

    # Step 2: 放大到 1920×1920（lanczos，仅调整分辨率）
    hd_output = base_output.replace(".mp4", "_hd.mp4")
    logger.info(f"[HD] Step 2/3: 放大到 1920x1920 (lanczos): {base_output}")
    r = subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", base_output,
            "-vf", "scale=1920:1920:flags=lanczos:force_original_aspect_ratio=decrease,pad=1920:1920:(ow-iw)/2:(oh-ih)/2",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k",
            hd_output,
        ],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"视频放大失败: {r.stderr[-500:]}")
    logger.info(f"[HD] 放大完成: {hd_output}")

    # Step 3: 水印
    final_output = hd_output
    if watermark and len(watermark) > 0:
        wm_text = watermark[0] if isinstance(watermark, list) else watermark
        final_output = hd_output.replace(".mp4", "_wm.mp4")
        _add_watermark(hd_output, wm_text, final_output, output_dir)
        logger.info(f"[HD] Step 3/3: 水印完成: {final_output}")
    else:
        logger.info("[HD] Step 3/3: 无水印，跳过")

    return {"output_file": final_output}


def _add_watermark(input_path, text, output_path, output_dir):
    """给视频右下角添加文字水印"""
    from PIL import Image, ImageDraw, ImageFont

    # 生成水印 PNG（半透明白字）
    wm = Image.new("RGBA", (400, 60), (0, 0, 0, 0))
    d = ImageDraw.Draw(wm)
    try:
        font = ImageFont.truetype(
            "/System/Library/Fonts/STHeiti Medium.ttc", size=32
        )
    except Exception:
        font = ImageFont.load_default()
    d.text((12, 10), text, fill=(255, 255, 255, 160), font=font)

    wm_dir = output_dir or os.path.dirname(output_path)
    wm_path = os.path.join(wm_dir, "watermark_overlay.png")
    wm.save(wm_path, "RGBA")

    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", input_path,
            "-i", wm_path,
            "-filter_complex", "[0:v][1:v]overlay=W-w-20:H-h-20[outv]",
            "-map", "[outv]",
            "-map", "0:a",
            "-c:v", "libx264",
            "-preset", "fast",
            "-c:a", "copy",
            output_path,
        ],
        capture_output=True,
        check=True,
    )
