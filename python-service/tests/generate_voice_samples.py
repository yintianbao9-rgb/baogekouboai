"""
声音样音自动生成
=================

读 resources/voices/manifest.json,对每个 voice 调用 MiniMax TTS 生成样音。
输出到 resources/voices/{sample_file}。

运行:cd python-service && source venv/bin/activate && python tests/generate_voice_samples.py

前置:qingyu.db 里配了 minimax_api_key 和 minimax_group_id

参数:
  --only voice_magnetic_male   只生成指定 voice
  --text "自定义文本"          覆盖 manifest 里的 sample_text
  --dry-run                    只打印计划,不实际生成
"""
import os
import sys
import json
import argparse
import logging
from pathlib import Path

TESTS_DIR = Path(__file__).parent
PROJECT_DIR = TESTS_DIR.parent
RESOURCES_DIR = PROJECT_DIR.parent / "resources"
MODULES_DIR = PROJECT_DIR / "modules"
sys.path.insert(0, str(MODULES_DIR))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("voice-samples")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="只生成指定 voice_id")
    parser.add_argument("--text", help="覆盖 sample_text(用于所有 voice)")
    parser.add_argument("--dry-run", action="store_true", help="只打印计划")
    parser.add_argument("--force", action="store_true", help="覆盖已存在的样音")
    args = parser.parse_args()

    manifest_path = RESOURCES_DIR / "voices" / "manifest.json"
    if not manifest_path.exists():
        logger.error(f"❌ manifest 不存在: {manifest_path}")
        return 1

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    voices = manifest.get("voices", [])
    if args.only:
        voices = [v for v in voices if v["id"] == args.only]
        if not voices:
            logger.error(f"❌ 没找到 voice: {args.only}")
            return 1

    print(f"\n=== 计划生成 {len(voices)} 个声音样音 ===\n")

    for v in voices:
        text = args.text or v.get("sample_text", "")
        sample_file = v.get("sample_file", f"{v['id']}.mp3")
        out_path = RESOURCES_DIR / "voices" / sample_file

        if out_path.exists() and not args.force:
            print(f"⏭️  {v['name']:<14} {sample_file:<32} 已存在,跳过(用 --force 覆盖)")
            continue

        print(f"🎙️  {v['name']:<14} voice_id={v.get('voice_id', '?'):<24} → {sample_file}")
        print(f"     文本: {text[:50]}...")

        if args.dry_run:
            continue

        try:
            from voiceCloneModule import soundClone
            result = soundClone(
                text=text,
                voice_id=v.get("voice_id", "male-qn-qingse"),
                model="speech-02-turbo",  # 用 turbo 便宜快
                output_path=str(out_path),
                emotion=v.get("default_emotion", ""),
                speed=v.get("default_speed", 1.0),
            )
            size_kb = os.path.getsize(out_path) / 1024
            print(f"     ✅ {size_kb:.0f}KB, {result['duration']:.1f}s")
        except Exception as e:
            print(f"     ❌ 失败: {e}")
            logger.exception(e)

    print(f"\n完成。样音位置: {RESOURCES_DIR / 'voices'}")
    print(f"运行 check 验证: python tests/check_resources.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
