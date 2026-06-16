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

logger = logging.getLogger("asrModule")

# ─── 配置读取 ───────────────────────────────────────
def _db_key(name):
    try:
        db = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")
        return sqlite3.connect(db).execute(
            "SELECT value FROM config WHERE key=?", (name,)
        ).fetchone()[0]
    except Exception:
        return ""


def speechRecognition(audio_file: str, language: str = "zh", use_itn: bool = True):
    """语音识别入口"""
    if not os.path.exists(audio_file):
        raise FileNotFoundError(f"音频文件不存在: {audio_file}")

    for handler in [
        ("faster-whisper", _whisper_recognize),
        ("火山引擎", _volcengine_recognize),
        ("DashScope", _dashscope_recognize),
        ("FunASR", _funasr_recognize),
    ]:
        name, fn = handler
        try:
            logger.info(f"[ASR] 尝试 {name}...")
            result = fn(audio_file)
            if result and result.get("text"):
                return result
        except Exception as e:
            logger.warning(f"[ASR] {name} 不可用: {e}")

    raise RuntimeError(
        "所有 ASR 引擎均不可用，请安装 faster-whisper "
        "(pip install faster-whisper) 或配置 API key"
    )


def _whisper_recognize(audio_file):
    """faster-whisper 本地模型（免费）"""
    import time
    from faster_whisper import WhisperModel

    t0 = time.time()
    logger.info("[ASR] faster-whisper base 模型识别中...")
    model = WhisperModel("base", device="auto", compute_type="int8")
    segments_raw, info = model.transcribe(
        audio_file,
        beam_size=5,
        language="zh",
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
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
        "language": info.language,
    }


def _volcengine_recognize(audio_file):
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
    body = json.dumps({
        "user": {"uid": key},
        "audio": {"data": audio_b64},
        "request": {"model_name": "bigmodel"},
    })
    result = subprocess.run(
        [
            "curl", "-s", "--max-time", "60", "-X", "POST",
            "https://openspeech.bytedance.com/api/v3/auc/bigmodel/recognize/flash",
        ]
        + [item for pair in [["-H", f"{k}: {v}"] for k, v in headers.items()] for item in pair]
        + ["-d", body],
        capture_output=True,
        text=True,
        timeout=65,
    )
    d = json.loads(result.stdout)
    if "result" not in d:
        raise Exception(f"火山引擎返回错误: {d}")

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


def _dashscope_recognize(audio_file):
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


def _funasr_recognize(audio_file, language):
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
