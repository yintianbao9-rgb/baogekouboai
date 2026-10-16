"""
语音识别模块 - 支持 faster-whisper / 火山引擎豆包 / DashScope / FunASR

多引擎优先级：faster-whisper > 火山引擎 > DashScope > FunASR
返回格式: {"text": "...", "segments": [...], "words": [...], "engine": "..."}
"""
import os
import json
import sqlite3
import subprocess
import base64
import logging
import re

logger = logging.getLogger("asrModule")

# ─── 配置读取 ───────────────────────────────────────
def _db_key(name):
    conn = None
    try:
        app_data = os.environ.get(
            "QINGYU_APP_DATA_DIR",
            os.path.expanduser("~/Library/Application Support/qingyu-clone"),
        )
        db = os.environ.get("QINGYU_MAIN_DB", os.path.join(app_data, "qingyu.db"))
        conn = sqlite3.connect(db)
        row = conn.execute(
            "SELECT value FROM config WHERE key=?", (name,)
        ).fetchone()
        return row[0] if row else ""
    except Exception:
        return ""
    finally:
        if conn:
            conn.close()


def speechRecognition(audio_file: str, language: str = "zh", use_itn: bool = True, context: str = ""):
    """语音识别入口"""
    if not os.path.exists(audio_file):
        raise FileNotFoundError(f"音频文件不存在: {audio_file}")

    errors = []
    for handler in [
        ("faster-whisper", _whisper_recognize),
        ("火山引擎", _volcengine_recognize),
        ("DashScope", _dashscope_recognize),
        ("FunASR", _funasr_recognize),
    ]:
        name, fn = handler
        try:
            logger.info(f"[ASR] 尝试 {name}...")
            result = fn(audio_file, language=language, use_itn=use_itn, context=context)
            if result and result.get("text"):
                result["text"] = _normalize_chinese_text(result["text"])
                for seg in result.get("segments", []):
                    if seg.get("text"):
                        seg["text"] = _normalize_chinese_text(seg["text"])
                return result
        except Exception as e:
            logger.warning(f"[ASR] {name} 不可用: {e}")
            errors.append(f"{name}: {str(e)[:160]}")

    raise RuntimeError(
        "所有 ASR 引擎均不可用。"
        "可安装 faster-whisper 并下载模型，或在设置中配置可用的火山/阿里 ASR。"
        f" 诊断: {'；'.join(errors)}"
    )


def _whisper_recognize(audio_file, language="zh", use_itn=True, context="", model_name=""):
    """faster-whisper 本地模型（免费）"""
    import time
    from faster_whisper import WhisperModel

    t0 = time.time()
    model_name = model_name or _db_key("whisper_model") or "small"
    logger.info(f"[ASR] faster-whisper {model_name} 模型识别中...")
    # Subtitle alignment does not need the heavier long-form recognition
    # profile. Keep CPU pressure bounded on the 16GB desktop runtime.
    model = WhisperModel(model_name, device="auto", compute_type="int8", cpu_threads=2)
    initial_prompt = _build_whisper_prompt(context)
    segments_raw, info = model.transcribe(
        audio_file,
        beam_size=5,
        language=language or "zh",
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
        initial_prompt=initial_prompt,
        word_timestamps=True,
    )

    full_text = ""
    segments = []
    words_all = []
    for seg in segments_raw:
        seg_start = round(seg.start, 2)
        seg_end = round(seg.end, 2)
        seg_text = seg.text.strip()
        full_text += seg_text
        seg_words = []
        if seg.words:
            for w in seg.words:
                seg_words.append({
                    "word": w.word,
                    "start": round(w.start, 2),
                    "end": round(w.end, 2),
                    "confidence": round(w.probability, 2),
                })
        segments.append({
            "start": seg_start,
            "end": seg_end,
            "text": seg_text,
            "words": seg_words,
        })
        words_all.extend(seg_words)

    elapsed = round(time.time() - t0, 1)
    logger.info(f"[ASR] 完成: {len(full_text)}字, {len(segments)}段, 耗时{elapsed}s")
    return {
        "text": full_text.strip(),
        "segments": segments,
        "words": words_all,
        "duration": round(info.duration, 1),
        "engine": "faster-whisper",
        "model": model_name,
        "language": info.language,
    }


def subtitleRecognition(audio_file: str, language: str = "zh", context: str = ""):
    """Low-memory local ASR dedicated to subtitle timestamps.

    This deliberately avoids paid ASR fallbacks and the default `small` model:
    subtitle timing must not make the whole desktop service unstable.
    """
    if not os.path.exists(audio_file):
        raise FileNotFoundError(f"音频文件不存在: {audio_file}")
    model_name = _db_key("subtitle_whisper_model") or "base"
    result = _whisper_recognize(audio_file, language=language, context=context, model_name=model_name)
    result["text"] = _normalize_chinese_text(result.get("text", ""))
    for segment in result.get("segments", []):
        if segment.get("text"):
            segment["text"] = _normalize_chinese_text(segment["text"])
    result["purpose"] = "subtitle_alignment"
    return result


def _volcengine_recognize(audio_file, language="zh", use_itn=True, context=""):
    """火山引擎豆包语音识别 - 录音文件极速版"""
    import uuid

    key = _db_key("volc_speech_app_key") or _db_key("huoshan_api_key")
    if not key:
        raise Exception("未配置火山引擎语音识别 Key")

    with open(audio_file, "rb") as f:
        audio_data = f.read()
        if len(audio_data) > 20 * 1024 * 1024:
            raise Exception("音频文件超过 20MB 限制")
        audio_b64 = base64.b64encode(audio_data).decode()

    headers = {
        "X-Api-Key": key,
        "X-Api-Resource-Id": "volc.bigasr.auc_turbo",
        "X-Api-Request-Id": str(uuid.uuid4()),
        "X-Api-Sequence": "-1",
        "Content-Type": "application/json",
    }
    body = {
        "user": {"uid": key},
        "audio": {"data": audio_b64},
        "request": {"model_name": "bigmodel"},
    }
    import requests
    response = requests.post(
        "https://openspeech.bytedance.com/api/v3/auc/bigmodel/recognize/flash",
        headers=headers,
        json=body,
        timeout=65,
    )
    try:
        d = response.json()
    except ValueError:
        raise Exception(f"火山引擎返回非 JSON(HTTP {response.status_code}): {response.text[:300]}")
    if "result" not in d:
        raise Exception(f"火山引擎返回错误(HTTP {response.status_code}): {d}")

    audio_info = d.get("audio_info", {})
    res = d.get("result", {})
    text = res.get("text", "")
    segments = []
    words_all = []
    for u in res.get("utterances", []):
        seg_start = round(u.get("start_time", 0) / 1000.0, 2)
        seg_end = round(u.get("end_time", 0) / 1000.0, 2)
        seg_text = u.get("text", "")
        seg_words = []
        for w in u.get("words", []):
            seg_words.append({
                "word": w.get("text", ""),
                "start": round(w.get("start_time", 0) / 1000.0, 2),
                "end": round(w.get("end_time", 0) / 1000.0, 2),
                "confidence": round(w.get("confidence", 0), 2),
            })
        segments.append({
            "start": seg_start, "end": seg_end, "text": seg_text, "words": seg_words
        })
        words_all.extend(seg_words)

    return {
        "text": text.strip(),
        "segments": segments,
        "words": words_all,
        "duration": round(audio_info.get("duration", 0) / 1000.0, 1),
        "engine": "volcengine-bigmodel",
    }


def _dashscope_recognize(audio_file, language="zh", use_itn=True, context=""):
    """阿里 DashScope ASR"""
    import dashscope

    key = _db_key("aliyun_api_key")
    if not key:
        raise Exception("未配置 aliyun_api_key")
    dashscope.api_key = key
    task = dashscope.audio.asr.Transcription.async_call(
        model="paraformer-v2",
        file_urls=[f"file://{audio_file}"],
        language_hints=["zh"],
    )
    r = dashscope.audio.asr.Transcription.wait(task)
    text = r.get("output", {}).get("results", [{}])[0].get(
        "transcription", {}
    ).get("text", "")
    return {
        "text": text.strip(),
        "segments": [],
        "words": [],
        "duration": 0,
        "engine": "dashscope",
    }


def _funasr_recognize(audio_file, language="zh", use_itn=True, context=""):
    """FunASR 本地模型（阿里达摩院，中文最强，需安装模型）"""
    from funasr import AutoModel

    model = AutoModel(
        model="iic/speech_paraformer-large_asr_nat-zh-cn-16k-common-vocab8404-pytorch",
        vad_model="iic/speech_fsmn_vad_zh-cn-16k-common-pytorch",
        punc_model="iic/punc_ct-transformer_zh-cn-common-vocab272727-pytorch",
    )
    result = model.generate(input=audio_file, batch_size_s=300)
    if not result:
        return {"text": "", "segments": [], "words": [], "engine": "funasr"}
    text = result[0].get("text", "")
    segments = []
    words_all = []
    for s in result[0].get("timestamp", []):
        segments.append({
            "start": round(s.get("start", 0) / 1000.0, 2),
            "end": round(s.get("end", 0) / 1000.0, 2),
            "text": s.get("text", ""),
            "words": [],
        })
    return {"text": text.strip(), "segments": segments, "words": words_all, "engine": "funasr"}


def _build_whisper_prompt(context: str = "") -> str:
    context = re.sub(r"\s+", " ", context or "").strip()
    base = "以下是一段中文抖音口播内容，请输出简体中文，保留自然标点。"
    if not context:
        return base
    return f"{base} 参考标题和话题：{context[:260]}"


def _normalize_chinese_text(text: str) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    try:
        from opencc import OpenCC
        text = OpenCC("t2s").convert(text)
    except Exception:
        text = _basic_traditional_to_simplified(text)
    text = re.sub(r"\s+", "", text)
    text = re.sub(r"([。！？!?，,、；;：:]){2,}", r"\1", text)
    return text.strip()


def _basic_traditional_to_simplified(text: str) -> str:
    table = str.maketrans({
        "歲": "岁", "這": "这", "個": "个", "對": "对", "裡": "里", "裏": "里",
        "麼": "么", "麼": "么", "麼": "么", "沒": "没", "來": "来", "發": "发",
        "現": "现", "實": "实", "為": "为", "會": "会", "醫": "医", "記": "记",
        "關": "关", "係": "系", "獲": "获", "與": "与", "應": "应", "種": "种",
        "過": "过", "從": "从", "讓": "让", "妳": "你", "們": "们", "愛": "爱",
        "獨": "独", "聲": "声", "體": "体", "號": "号", "視": "视", "頻": "频",
    })
    return text.translate(table)
