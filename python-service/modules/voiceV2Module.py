"""
语音克隆 V2（情感版）- MiniMax API
MiniMax speech-02 系列原生支持 7 种情感
"""
from voiceCloneModule import soundClone, listVoices, voiceClone, _get_api_key


def soundClone(
    mode: str = "preset",
    text: str = "",
    prompt_text: str = "",
    prompt_audio_path: str = "",
    output_path: str = "",
    speed: float = 1.0,
    emotions: list = None,
    emotion_weight: float = 0.5,
    emotion_text: str = None,
    emotion_ref_audio_path: str = None,
    high_performance: bool = False,
    voice_id: str = "male-qn-qingse",
    model: str = "speech-02-hd",
    volume: float = 1.0,
    pitch: int = 0
):
    """
    MiniMax V2 - 支持情感参数

    情感映射（MiniMax 原生支持）:
    happy, sad, angry, fearful, disgusted, surprised, neutral
    """
    # 情感映射
    EMOTION_MAP = {
        "高兴": "happy", "伤心": "sad", "生气": "angry",
        "害怕": "fearful", "嫌弃": "disgusted", "惊讶": "surprised",
        "平静": "neutral", "": ""
    }
    emotion = ""
    if emotions and len(emotions) > 0:
        emotion = EMOTION_MAP.get(emotions[0], emotions[0].lower() if emotions[0] else "")

    # 高清模式用 hd 模型
    if high_performance:
        model = "speech-02-hd"

    return soundClone(
        mode=mode, text=text, prompt_text=prompt_text,
        prompt_audio_path=prompt_audio_path,
        output_path=output_path, speed=speed,
        voice_id=voice_id, model=model,
        emotion=emotion, volume=volume, pitch=pitch
    )
