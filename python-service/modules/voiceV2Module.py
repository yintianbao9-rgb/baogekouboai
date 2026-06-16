"""
语音克隆 V2（情感版）- MiniMax API
MiniMax speech-02 系列原生支持 7 种情感
"""
from voiceCloneModule import soundClone as _v1_soundClone, listVoices, voiceClone

# 情感中文 → 英文映射
_EMOTION_MAP = {
    "高兴": "happy",
    "开心": "happy",
    "伤心": "sad",
    "生气": "angry",
    "害怕": "fearful",
    "嫌弃": "disgusted",
    "惊讶": "surprised",
    "平静": "neutral",
}


def soundClone(
    text: str = "",
    prompt_text: str = "",
    prompt_audio_path: str = "",
    output_path: str = "",
    speed: float = 1.0,
    emotions: list = None,
    voice_id: str = "male-qn-qingse",
    model: str = "speech-02-hd",
    volume: float = 1.0,
    pitch: int = 0,
    high_performance: bool = False,
):
    """
    MiniMax V2 - 支持情感参数

    参数:
        emotions: 中文情感词列表，如 ["开心"] 或 ["生气"]
        high_performance: True 时强制使用 speech-02-hd
    """
    if high_performance:
        model = "speech-02-hd"

    emotion = ""
    if emotions and len(emotions) > 0:
        raw = emotions[0]
        emotion = _EMOTION_MAP.get(raw, raw.lower() if raw else "")

    return _v1_soundClone(
        text=text,
        prompt_text=prompt_text,
        prompt_audio_path=prompt_audio_path,
        output_path=output_path,
        speed=speed,
        voice_id=voice_id,
        model=model,
        emotion=emotion,
        volume=volume,
        pitch=pitch,
    )
