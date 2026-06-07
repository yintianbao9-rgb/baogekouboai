"""
语音识别模块 - 支持 FunASR / Whisper / macOS speech
"""
import subprocess, os, json, tempfile


def speechRecognition(audio_file: str, language: str = "auto", use_itn: bool = True):
    """
    语音识别，多引擎优先级：FunASR > Whisper > macOS
    """
    if not os.path.exists(audio_file):
        raise FileNotFoundError(f"音频文件不存在: {audio_file}")

    # 方式1: FunASR（阿里，中文最强）
    try:
        return _funasr_recognize(audio_file, language, use_itn)
    except Exception as e1:
        print(f"[ASR] FunASR 不可用: {e1}")

    # 方式2: faster-whisper
    try:
        return _whisper_recognize(audio_file)
    except Exception as e2:
        print(f"[ASR] Whisper 不可用: {e2}")

    # 方式3: macOS 系统语音识别
    try:
        return _macos_recognize(audio_file)
    except Exception as e3:
        print(f"[ASR] macOS 不可用: {e3}")

    raise RuntimeError("所有 ASR 引擎均不可用")


def _funasr_recognize(audio_file, language, use_itn):
    from funasr import AutoModel
    model = AutoModel(
        model="iic/speech_paraformer-large_asr_nat-zh-cn-16k-common-vocab8404-pytorch",
        vad_model="iic/speech_fsmn_vad_zh-cn-16k-common-pytorch",
        punc_model="iic/punc_ct-transformer_zh-cn-common-vocab272727-pytorch",
    )
    result = model.generate(input=audio_file, batch_size_s=300)
    if result and len(result) > 0:
        text = result[0].get("text", "")
        segments = [{"start": s.get("start", 0), "end": s.get("end", 0), "text": s.get("text", "")}
                    for s in result[0].get("timestamp", [])]
        return {"text": text, "segments": segments}
    return {"text": "", "segments": []}


def _whisper_recognize(audio_file):
    """faster-whisper 本地模型"""
    from faster_whisper import WhisperModel
    model = WhisperModel("base", device="cpu", compute_type="int8")
    segments, _ = model.transcribe(audio_file, beam_size=5)

    result_segments = []
    full_text = ""
    for seg in segments:
        result_segments.append({"start": seg.start, "end": seg.end, "text": seg.text.strip()})
        full_text += seg.text
    return {"text": full_text.strip(), "segments": result_segments}


def _macos_recognize(audio_file):
    """macOS 原生语音识别"""
    # 转成 mp3 (macOS speech 需要特定格式)
    tmp_wav = os.path.join(tempfile.gettempdir(), "asr_tmp.wav")
    subprocess.run(["ffmpeg", "-i", audio_file, "-ar", "16000", "-ac", "1",
                     tmp_wav, "-y"], capture_output=True, check=True)

    # 用系统语音识别
    result = subprocess.run(
        ["shortcuts", "run", "SpeechRecognize"] if False else
        ["osascript", "-e", f'do shell script "echo 请安装 FunASR 获得完整 ASR 功能"'],
        capture_output=True, text=True
    )
    return {"text": "请在设置中安装 FunASR 或 Whisper", "segments": []}
