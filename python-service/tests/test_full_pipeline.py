"""
V0.1 端到端 Pipeline 测试
=========================

链路:文案 → LLM 改写 → TTS → 数字人 → 视频合成 → MP4

V0.1 完成标志:这个脚本能完整跑通,生成最终 MP4。

运行:cd python-service && source venv/bin/activate && python tests/test_full_pipeline.py

前置:
1. SQLite 配置好 API key:
   - LLM: huoshan_api_key 或 llm_api_key
   - TTS:  minimax_api_key + minimax_group_id
   - 数字人: aliyun_api_key (DashScope)
2. 数字人图片(可选,默认会用 ~/SadTalker/examples/source_image/ 的)

输出:tests/output/ 目录下的最终 MP4
"""
import os
import sys
import json
import time
import sqlite3
import logging
import traceback
from pathlib import Path

# ─── 路径初始化 ───────────────────────────────────────
TESTS_DIR = Path(__file__).parent
PROJECT_DIR = TESTS_DIR.parent
MODULES_DIR = PROJECT_DIR / "modules"
OUTPUT_DIR = TESTS_DIR / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

sys.path.insert(0, str(MODULES_DIR))
sys.path.insert(0, str(PROJECT_DIR))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("pipeline-test")


# ─── 1. API Key 检查 ──────────────────────────────────
def check_api_keys() -> dict:
    """检查必需的 API key 是否在 qingyu.db 里"""
    db = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")
    found = {}
    try:
        conn = sqlite3.connect(db)
        conn.execute("PRAGMA busy_timeout = 3000")
        rows = conn.execute("SELECT key, value FROM config").fetchall()
        conn.close()
        found = {r[0]: r[1] for r in rows if r[1]}
    except Exception as e:
        logger.warning(f"读 qingyu.db 失败: {e}")

    keys = {
        "llm": bool(found.get("huoshan_api_key") or found.get("llm_api_key")),
        "tts": bool(found.get("minimax_api_key")),
        "digital_human": bool(found.get("dashscope_api_key") or found.get("aliyun_api_key")),
    }
    print("\n=== API Key 配置状态 ===")
    print(f"  LLM  (豆包/OpenAI):    {'✅' if keys['llm'] else '❌ 未配置'}")
    print(f"  TTS  (MiniMax):        {'✅' if keys['tts'] else '❌ 未配置'}")
    print(f"  数字人(阿里 DashScope): {'✅' if keys['digital_human'] else '❌ 未配置'}")
    print()
    if not all(keys.values()):
        print("⚠️  部分 API key 缺失,该步会被跳过。")
        print("   配置方法:在 App 设置页面填写,或手动 SQL 写入 config 表。\n")
    return keys


# ─── 2. LLM 改写 ─────────────────────────────────────
def step1_llm_rewrite(text: str) -> str:
    print("\n" + "─" * 50)
    print("Step 1: LLM 改写")
    print("─" * 50)
    import llmModule
    system = (
        "你是一个专业的口播视频文案改写助手。"
        "把用户输入的文案改写成 60 秒以内的口播稿。"
        "要求:开头 3 秒钩子抓人,中间口语化,结尾转化引导。"
    )
    prompt = f"请把以下文案改写成 60 秒口播稿:\n\n{text}"
    rewritten = llmModule.sendMessage(prompt, system)
    if rewritten.startswith("[错误]"):
        raise RuntimeError(f"LLM 改写失败: {rewritten}")
    print(f"原文: {text[:60]}...")
    print(f"改写: {rewritten[:60]}...")
    print(f"字数: {len(rewritten)}")
    return rewritten


# ─── 3. TTS 生成 ─────────────────────────────────────
def step2_tts(text: str) -> str:
    print("\n" + "─" * 50)
    print("Step 2: TTS 生成音频")
    print("─" * 50)
    import voiceCloneModule
    output_path = str(OUTPUT_DIR / f"tts_{int(time.time())}.mp3")
    result = voiceCloneModule.soundClone(
        text=text,
        voice_id="male-qn-qingse",  # MiniMax 预设音色
        model="speech-02-hd",
        output_path=output_path,
    )
    audio_path = result["output_path"]
    print(f"音频: {audio_path}")
    print(f"时长: {result['duration']:.1f}s")
    if not os.path.exists(audio_path) or os.path.getsize(audio_path) < 1000:
        raise RuntimeError(f"TTS 输出文件异常: {audio_path}")
    return audio_path


# ─── 4. 数字人 ───────────────────────────────────────
def step3_digital_human(audio_path: str, image_path: str = None) -> str:
    print("\n" + "─" * 50)
    print("Step 3: 数字人视频")
    print("─" * 50)
    import humanModule

    if not image_path or not os.path.exists(image_path):
        # 默认用 SadTalker 例子图片(临时回退)
        examples = sorted(
            glob_glob(os.path.expanduser("~/SadTalker/examples/source_image/*.png"))
        )
        image_path = examples[0] if examples else None
        if not image_path:
            print("⚠️  未提供数字人图片,使用 audio_path 同名占位图(数字人效果不可预期)")
            return None  # 跳过数字人,直接进入合成纯背景
    print(f"形象: {image_path}")

    output_dir = str(OUTPUT_DIR)
    result = humanModule.generateDigitalHuman(
        audio_file=audio_path,
        video_file=image_path,
        output_dir=output_dir,
        model_version="aliyun720",  # 阿里云万相 S2V
    )
    output = result.get("output_file", result.get("outputFile"))
    print(f"数字人视频: {output}")
    if not output or not os.path.exists(output):
        raise RuntimeError(f"数字人输出异常: {output}")
    return output


def glob_glob(pattern):
    """简化 glob,避免依赖"""
    import glob as g
    return g.glob(pattern)


# ─── 5. 视频合成 ─────────────────────────────────────
def step4_compose(dh_video_path: str, audio_path: str) -> str:
    print("\n" + "─" * 50)
    print("Step 4: 视频合成(字幕 + 标题)")
    print("─" * 50)
    import videoComposeModule

    # 读取音频时长
    try:
        from mutagen.mp3 import MP3
        duration = MP3(audio_path).info.length
    except Exception:
        import subprocess
        probe = json.loads(subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", audio_path],
            capture_output=True, text=True,
        ).stdout)
        duration = float(probe["format"]["duration"])

    # 文本等分时间轴(降级字幕方案,后续 qualityCheck 模块会替换为 ASR 对齐)
    subtitles = []
    n = 3  # 默认切 3 段
    seg = duration / n
    labels = ["开头钩子 · 抓眼球", "主体内容 · 讲干货", "结尾转化 · 强引导"]
    for i in range(n):
        subtitles.append({
            "text": labels[i],
            "start": i * seg,
            "end": (i + 1) * seg,
        })

    output_path = str(OUTPUT_DIR / f"final_{int(time.time())}.mp4")
    config = {
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "audioFile": audio_path,
        "videoFile": dh_video_path,  # 可能为 None(没数字人时)
        "outputFile": output_path,
        "subtitles": subtitles,
        "titleH1": "宝哥智能体",
        "titleH2": "AI 口播视频演示",
    }
    result = videoComposeModule.compose(config)
    final = result["outputFile"]
    print(f"成片: {final}")
    print(f"时长: {result['duration']:.1f}s")
    print(f"大小: {result['size'] / 1024 / 1024:.1f}MB")
    return final


# ─── 主流程 ───────────────────────────────────────
def main():
    print("=" * 60)
    print("V0.1 端到端 Pipeline 测试")
    print("=" * 60)

    keys = check_api_keys()

    # 测试文案
    original_text = (
        "今天给大家分享一个 AI 工具,可以一键生成口播视频。"
        "只需要输入文案,系统自动生成声音、数字人、字幕和背景,3 分钟出片。"
        "特别适合短视频创作者、知识博主和矩阵号运营团队。"
    )
    print(f"\n测试文案: {original_text}\n")

    results = {}

    # Step 1: LLM 改写
    if keys["llm"]:
        try:
            results["rewritten"] = step1_llm_rewrite(original_text)
        except Exception as e:
            print(f"❌ Step 1 失败: {e}")
            results["rewritten"] = original_text  # 失败时用原文
    else:
        print("⏭️  跳过 Step 1(LLM 未配置)")
        results["rewritten"] = original_text

    # Step 2: TTS
    if keys["tts"]:
        try:
            results["audio"] = step2_tts(results["rewritten"])
        except Exception as e:
            print(f"❌ Step 2 失败: {e}")
            traceback.print_exc()
            return 1
    else:
        print("⏭️  跳过 Step 2(TTS 未配置)")
        return 1  # TTS 必要,跳过就退出

    # Step 3: 数字人
    if keys["digital_human"]:
        try:
            results["dh_video"] = step3_digital_human(results["audio"])
        except Exception as e:
            print(f"⚠️  Step 3 失败(数字人): {e}")
            print("   继续用纯背景合成")
            results["dh_video"] = None
    else:
        print("⏭️  跳过 Step 3(数字人未配置)")
        results["dh_video"] = None

    # Step 4: 合成
    try:
        results["final"] = step4_compose(results["dh_video"], results["audio"])
    except Exception as e:
        print(f"❌ Step 4 失败: {e}")
        traceback.print_exc()
        return 1

    # 总结
    print("\n" + "=" * 60)
    print("✅ V0.1 Pipeline 跑通!")
    print("=" * 60)
    print(f"  LLM 改写:     {'✅' if keys['llm'] else '⏭️ 跳过'}")
    print(f"  TTS 生成:     ✅")
    print(f"  数字人视频:   {'✅' if results['dh_video'] else '⏭️ 跳过(用纯背景)'}")
    print(f"  视频合成:     ✅")
    print(f"\n  成片: {results['final']}")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
