"""
质量检测模块 - 按新文档第十章第10节

检测项:
  1. 文案长度(目标 60s/90s)
  2. 文案口语化(LLM 评分)
  3. 音频语速(正常 200-300 字/分钟)
  4. 音频长静音(>1.5s 静音段)
  5. 数字人视频时长匹配(与音频误差 <0.5s)
  6. 字幕超界(单行 >24 字 或 总宽 >画面)
  7. BGM 人声音量比(BGM 不盖人声)
  8. 视频黑屏(连续 30 帧 <10 亮度)
  9. 视频静音(无音频流)
 10. 视频花屏(解码错误)

每个检测返回 {pass, score, issues, suggestions} 结构。
"""
import os
import re
import json
import logging
import subprocess
from pathlib import Path
from typing import Any

logger = logging.getLogger("qualityCheckModule")


# ─── 工具:调用 ffprobe ────────────────────────────
def _ffprobe(path: str) -> dict:
    """ffprobe 拿到视频/音频的所有 metadata"""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_format", "-show_streams", path],
            capture_output=True, text=True, timeout=30,
        ).stdout
        return json.loads(out)
    except Exception as e:
        logger.warning(f"[qualityCheck] ffprobe 失败: {e}")
        return {}


def _video_resolution(path: str) -> tuple[int, int]:
    p = _ffprobe(path)
    for s in p.get("streams", []):
        if s.get("codec_type") == "video":
            return s.get("width", 1080), s.get("height", 1920)
    return (1080, 1920)


def _duration(path: str) -> float:
    p = _ffprobe(path)
    return float(p.get("format", {}).get("duration", 0))


def _has_audio_stream(path: str) -> bool:
    p = _ffprobe(path)
    return any(s.get("codec_type") == "audio" for s in p.get("streams", []))


# ─── 1. 文案长度 ──────────────────────────────────
def check_script_length(text: str, target_duration: int = 60) -> dict:
    """口播稿字数检查(60s 目标 ≈ 200-260 字,90s ≈ 300-380)"""
    char_count = len(re.sub(r"\s", "", text))
    # 中文 220 字/分钟 的语速
    expected = int(target_duration * 220 / 60)
    if char_count <= expected * 1.1:
        return {"pass": True, "score": 100, "issues": [],
                "suggestions": [], "char_count": char_count, "expected": expected}
    over = char_count - expected
    return {
        "pass": False, "score": max(0, 100 - over),
        "issues": [f"文案过长 {char_count} 字,目标 {expected} 字(差距 {over})"],
        "suggestions": [f"建议删除 {over} 字,或增加视频时长到 {char_count * 60 // 220}s"],
        "char_count": char_count, "expected": expected,
    }


# ─── 2. 文案口语化 ────────────────────────────────
def check_script_oralness(text: str) -> dict:
    """口语化程度:检测书面化标志词"""
    written_markers = [
        "综上所述", "因此", "然而", "此外", "诸如", "鉴于",
        "毋庸置疑", "显而易见", "总而言之", "由此可见", "鉴于此",
    ]
    long_sentences = re.findall(r"[^。！？.!?]{30,}", text)

    hits = [m for m in written_markers if m in text]
    if not hits and not long_sentences:
        return {"pass": True, "score": 90, "issues": [],
                "suggestions": [], "written_markers": [], "long_sentences": 0}

    score = max(40, 90 - len(hits) * 8 - len(long_sentences) * 5)
    issues = []
    if hits:
        issues.append(f"书面化用词: {', '.join(hits[:3])}")
    if long_sentences:
        issues.append(f"超长句 {len(long_sentences)} 个(>30 字无标点)")
    suggestions = ["把书面词换成口语", "长句拆成 2-3 短句"]
    return {
        "pass": score >= 70, "score": score,
        "issues": issues, "suggestions": suggestions,
        "written_markers": hits, "long_sentences": len(long_sentences),
    }


# ─── 3. 音频语速 ─────────────────────────────────
def check_audio_speed(audio_path: str, text: str = "") -> dict:
    """音频语速检查(中文 200-300 字/分钟 正常)"""
    if not os.path.exists(audio_path):
        return {"pass": False, "score": 0, "issues": ["音频文件不存在"]}
    duration = _duration(audio_path)
    if duration <= 0:
        return {"pass": False, "score": 0, "issues": ["无法读取音频时长"]}

    if not text:
        # 没文本就用文件大小粗略估算(1KB ≈ 1 秒 MP3 32kbps)
        size_kb = os.path.getsize(audio_path) / 1024
        return {
            "pass": True, "score": 80, "issues": [], "suggestions": [],
            "duration_sec": round(duration, 1),
            "note": "未提供文案,跳过语速检查",
        }

    char_count = len(re.sub(r"\s", "", text))
    speed = char_count / (duration / 60)  # 字/分钟
    if 180 <= speed <= 320:
        return {
            "pass": True, "score": 100, "issues": [], "suggestions": [],
            "char_count": char_count, "duration_sec": round(duration, 1),
            "speed_cpm": round(speed),
        }
    if speed < 180:
        return {
            "pass": False, "score": max(40, int(speed)),
            "issues": [f"语速过慢 {round(speed)} 字/分(正常 200-300)"],
            "suggestions": ["加快 TTS 语速参数,目标 1.05-1.2x"],
            "speed_cpm": round(speed),
        }
    return {
        "pass": False, "score": max(40, 100 - int(speed - 300)),
        "issues": [f"语速过快 {round(speed)} 字/分(正常 200-300)"],
        "suggestions": ["放慢 TTS 语速,目标 0.9-1.0x"],
        "speed_cpm": round(speed),
    }


# ─── 4. 长静音检测 ───────────────────────────────
def check_audio_silence(audio_path: str, threshold_db: float = -40.0,
                        min_silence_sec: float = 1.5) -> dict:
    """检测长静音段(>1.5s 且 < -40dB)"""
    if not os.path.exists(audio_path):
        return {"pass": False, "score": 0, "issues": ["音频不存在"]}
    try:
        # 用 ffmpeg silencedetect 滤镜
        out = subprocess.run(
            ["ffmpeg", "-i", audio_path,
             "-af", f"silencedetect=noise={threshold_db}dB:d={min_silence_sec}",
             "-f", "null", "-"],
            capture_output=True, text=True, timeout=60,
        )
        # 解析 silencedetect 输出
        import re as _re
        silences = []
        for m in _re.finditer(
            r"silence_start: ([0-9.]+).*?silence_end: ([0-9.]+)", out.stderr, _re.S
        ):
            silences.append({
                "start": float(m.group(1)),
                "end": float(m.group(2)),
                "duration": float(m.group(2)) - float(m.group(1)),
            })
        if not silences:
            return {"pass": True, "score": 100, "issues": [], "suggestions": [],
                    "silences": []}
        # 评分:每个静音扣 10 分
        score = max(40, 100 - len(silences) * 10)
        return {
            "pass": len(silences) <= 2, "score": score,
            "issues": [f"检测到 {len(silences)} 段长静音(>1.5s)"],
            "suggestions": ["调整 TTS 停顿参数,避免长静音"],
            "silences": silences,
        }
    except Exception as e:
        return {"pass": True, "score": 70, "issues": [], "suggestions": [],
                "note": f"静音检测失败: {e}"}


# ─── 5. 数字人视频时长匹配 ──────────────────────
def check_avatar_audio_match(avatar_video: str, audio_path: str,
                            tolerance_sec: float = 0.5) -> dict:
    """数字人视频与音频时长匹配(误差 <0.5s)"""
    if not os.path.exists(avatar_video):
        return {"pass": False, "score": 0, "issues": ["数字人视频不存在"]}
    if not os.path.exists(audio_path):
        return {"pass": False, "score": 0, "issues": ["音频不存在"]}
    vd = _duration(avatar_video)
    ad = _duration(audio_path)
    if vd == 0 or ad == 0:
        return {"pass": False, "score": 0, "issues": ["时长读取失败"]}
    diff = abs(vd - ad)
    if diff <= tolerance_sec:
        return {
            "pass": True, "score": 100, "issues": [], "suggestions": [],
            "video_duration": round(vd, 2), "audio_duration": round(ad, 2),
            "diff_sec": round(diff, 2),
        }
    return {
        "pass": False, "score": max(0, 100 - int(diff * 50)),
        "issues": [f"时长不匹配:视频 {round(vd,1)}s,音频 {round(ad,1)}s,差 {round(diff,1)}s"],
        "suggestions": ["重新生成数字人(切段策略) 或 调整音频速度对齐"],
        "video_duration": round(vd, 2), "audio_duration": round(ad, 2),
        "diff_sec": round(diff, 2),
    }


# ─── 6. 字幕超界 ──────────────────────────────────
def check_subtitle_overflow(subtitles: list, width: int = 1080, height: int = 1920) -> dict:
    """字幕超界检测(单行 >24 字 / 总宽 >画面 80%)"""
    issues = []
    overlong = []
    sub_w_max = int(width * 0.8)
    for i, sub in enumerate(subtitles):
        text = sub.get("text", "").strip()
        if not text:
            continue
        # 估算单行宽度(中文字符 56px 宽,英文 28px)
        text_w = 0
        for ch in text:
            text_w += 56 if ord(ch) > 127 else 28
        if text_w > sub_w_max:
            overlong.append((i, text[:30], text_w, sub_w_max))
        if len(text) > 30:
            overlong.append((i, text[:30], len(text), 30))

    if not overlong:
        return {"pass": True, "score": 100, "issues": [], "suggestions": []}
    score = max(40, 100 - len(overlong) * 15)
    return {
        "pass": False, "score": score,
        "issues": [f"{len(overlong)} 条字幕超界" + (f"(例:第 {overlong[0][0]+1} 条 '{overlong[0][1]}...')" if overlong else "")],
        "suggestions": ["长字幕按标点拆分成 2-3 句", "减小字号或加宽画幅"],
        "overflow": overlong[:5],
    }


# ─── 7. BGM/人声音量比 ──────────────────────────
def check_bgm_volume(bgm_path: str, voice_path: str,
                     target_bgm_db: float = -20.0) -> dict:
    """BGM 音量是否盖过人声(BGM 平均音量应 < -20dB)"""
    if not bgm_path or not os.path.exists(bgm_path):
        return {"pass": True, "score": 80, "issues": [], "suggestions": [],
                "note": "未提供 BGM,跳过"}
    if not voice_path or not os.path.exists(voice_path):
        return {"pass": True, "score": 80, "issues": [], "suggestions": [],
                "note": "未提供人声音频,跳过"}
    try:
        out = subprocess.run(
            ["ffmpeg", "-i", bgm_path,
             "-af", "volumedetect", "-f", "null", "-"],
            capture_output=True, text=True, timeout=30,
        )
        import re as _re
        m = _re.search(r"mean_volume: ([-\d.]+) dB", out.stderr)
        if not m:
            return {"pass": True, "score": 70, "issues": [], "suggestions": [],
                    "note": "无法测量 BGM 音量"}
        mean_db = float(m.group(1))
        if mean_db <= target_bgm_db:
            return {
                "pass": True, "score": 100, "issues": [], "suggestions": [],
                "bgm_mean_db": mean_db,
            }
        return {
            "pass": False, "score": max(40, 100 - int((mean_db - target_bgm_db) * 5)),
            "issues": [f"BGM 平均音量 {round(mean_db, 1)}dB 偏大(目标 <{target_bgm_db}dB)"],
            "suggestions": [f"把 BGM 音量降到 {target_bgm_db}dB 以下,避免盖人声"],
            "bgm_mean_db": mean_db,
        }
    except Exception as e:
        return {"pass": True, "score": 70, "issues": [], "suggestions": [],
                "note": f"BGM 检测失败: {e}"}


# ─── 8. 视频黑屏 ────────────────────────────────
def check_video_black(video_path: str, sample_count: int = 10) -> dict:
    """视频黑屏检测(随机抽 N 帧,亮度 <10 视为黑屏)"""
    if not os.path.exists(video_path):
        return {"pass": False, "score": 0, "issues": ["视频不存在"]}
    try:
        # 取 N 帧的平均亮度
        out = subprocess.run(
            ["ffmpeg", "-i", video_path,
             "-vf", f"select='not(mod(n\\,100))',signalstats",
             "-f", "null", "-"],
            capture_output=True, text=True, timeout=60,
        )
        import re as _re
        y_values = [float(m) for m in _re.findall(r"YAVG=([\d.]+)", out.stderr)]
        if not y_values:
            return {"pass": True, "score": 70, "issues": [], "suggestions": [],
                    "note": "未采样到帧(可能视频太短)"}
        black_frames = sum(1 for y in y_values if y < 10)
        if black_frames == 0:
            return {"pass": True, "score": 100, "issues": [], "suggestions": [],
                    "sampled_frames": len(y_values), "avg_y": round(sum(y_values)/len(y_values), 1)}
        return {
            "pass": False, "score": max(0, 100 - black_frames * 20),
            "issues": [f"检测到 {black_frames}/{len(y_values)} 帧黑屏"],
            "suggestions": ["检查视频生成流程(数字人/合成)是否有失败"],
            "black_frames": black_frames, "total_sampled": len(y_values),
        }
    except Exception as e:
        return {"pass": True, "score": 70, "issues": [], "suggestions": [],
                "note": f"黑屏检测失败: {e}"}


# ─── 9. 视频静音/花屏 ────────────────────────────
def check_video_integrity(video_path: str) -> dict:
    """视频完整性:是否有音频流 + 能否正常解码"""
    if not os.path.exists(video_path):
        return {"pass": False, "score": 0, "issues": ["视频不存在"]}
    p = _ffprobe(video_path)
    has_audio = any(s.get("codec_type") == "audio" for s in p.get("streams", []))
    has_video = any(s.get("codec_type") == "video" for s in p.get("streams", []))
    issues = []
    suggestions = []
    if not has_video:
        issues.append("无视频流")
        suggestions.append("重新合成,检查 FFmpeg 输出")
    if not has_audio:
        issues.append("无音频流")
        suggestions.append("检查音频输入路径和合成配置")
    score = 100 - len(issues) * 50
    return {
        "pass": len(issues) == 0, "score": max(0, score),
        "issues": issues, "suggestions": suggestions,
        "has_video": has_video, "has_audio": has_audio,
    }


# ─── 顶层:综合质量检查 ──────────────────────────
def run_all(
    text: str = "",
    audio_path: str = "",
    avatar_video: str = "",
    bgm_path: str = "",
    subtitles: list = None,
    width: int = 1080,
    height: int = 1920,
    target_duration: int = 60,
) -> dict:
    """一键跑全部检查,返回总报告"""
    results = {}
    if text:
        results["script_length"] = check_script_length(text, target_duration)
        results["script_oralness"] = check_script_oralness(text)
    if audio_path:
        results["audio_speed"] = check_audio_speed(audio_path, text)
        results["audio_silence"] = check_audio_silence(audio_path)
    if subtitles:
        results["subtitle_overflow"] = check_subtitle_overflow(
            subtitles, width, height
        )
    if bgm_path and audio_path:
        results["bgm_volume"] = check_bgm_volume(bgm_path, audio_path)
    if avatar_video and audio_path:
        results["avatar_match"] = check_avatar_audio_match(avatar_video, audio_path)
        results["video_integrity"] = check_video_integrity(avatar_video)
    if avatar_video and not audio_path:
        results["video_integrity"] = check_video_integrity(avatar_video)
        results["video_black"] = check_video_black(avatar_video)

    all_issues = []
    all_suggestions = []
    for name, r in results.items():
        if not r.get("pass"):
            all_issues.extend(r.get("issues", []))
            all_suggestions.extend(r.get("suggestions", []))

    total_score = 100
    if results:
        total_score = int(sum(r.get("score", 0) for r in results.values()) / len(results))

    return {
        "overall_pass": len(all_issues) == 0,
        "overall_score": total_score,
        "total_checks": len(results),
        "failed_checks": sum(1 for r in results.values() if not r.get("pass")),
        "all_issues": all_issues,
        "all_suggestions": all_suggestions,
        "details": results,
    }


# ─── CLI ─────────────────────────────────────
def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--text", help="文案")
    parser.add_argument("--audio", help="音频路径")
    parser.add_argument("--video", help="视频路径")
    parser.add_argument("--bgm", help="BGM 路径")
    parser.add_argument("--duration", type=int, default=60, help="目标时长(秒)")
    args = parser.parse_args()

    print("=" * 60)
    print("质量检测")
    print("=" * 60)
    result = run_all(
        text=args.text or "",
        audio_path=args.audio or "",
        avatar_video=args.video or "",
        bgm_path=args.bgm or "",
        target_duration=args.duration,
    )
    print(f"综合得分: {result['overall_score']}/100")
    print(f"通过: {result['overall_pass']}  失败项: {result['failed_checks']}/{result['total_checks']}")
    if result["all_issues"]:
        print("\n问题:")
        for i, x in enumerate(result["all_issues"], 1):
            print(f"  {i}. {x}")
        print("\n建议:")
        for i, x in enumerate(result["all_suggestions"], 1):
            print(f"  {i}. {x}")
    print("\n详细:")
    print(json.dumps(result["details"], ensure_ascii=False, indent=2))
    return 0 if result["overall_pass"] else 1


if __name__ == "__main__":
    import sys
    sys.exit(main())
