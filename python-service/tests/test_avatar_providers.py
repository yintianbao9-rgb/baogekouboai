"""
V0.1 数字人 Provider 冒烟测试
=============================

Provider 冒烟原则:
  1. 默认只验 HeyGen 本地配置，不提交生成任务，避免烧额度。
  2. 阿里云/火山/云端 GPU 属于付费或不稳定外部 Provider，必须显式指定才跑。

运行:cd python-service && source venv/bin/activate && python tests/test_avatar_providers.py

用法:
  --provider aliyun720     只测一个
  --provider all           默认只测 HeyGen 配置
  --include-paid-external  all 模式下额外跑阿里云/火山/云端 GPU
  --audio <path>           测试音频(默认 /tmp/test_audio.wav)
  --image <path>           测试图片(默认 ~/SadTalker/examples/source_image/xxx.png)
  --output-dir <path>      输出目录(默认 tests/output)
"""
import os
import sys
import json
import time
import glob
import sqlite3
import argparse
import logging
import subprocess
import traceback
from pathlib import Path

TESTS_DIR = Path(__file__).parent
MODULES_DIR = TESTS_DIR.parent / "modules"
sys.path.insert(0, str(MODULES_DIR))
sys.path.insert(0, str(TESTS_DIR.parent))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("provider-smoke")


def _db_keys() -> dict:
    """读 qingyu.db 里的 API key 状态"""
    db = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")
    found = {}
    try:
        conn = sqlite3.connect(db)
        rows = conn.execute("SELECT key, value FROM config").fetchall()
        conn.close()
        found = {r[0]: r[1] for r in rows if r[1]}
    except Exception as e:
        logger.warning(f"读 qingyu.db 失败: {e}")
    return {
        "aliyun": bool(found.get("dashscope_api_key") or found.get("aliyun_api_key")),
        "volcengine": bool(found.get("volcengine_ak") and found.get("volcengine_sk")),
        "cloud_gpu_ssh": bool(os.path.exists(os.path.expanduser("~/.ssh/qingyu_cloud_ed25519"))),
    }


def _run_heygen_config_check() -> dict:
    """只检查 HeyGen 本地配置，不提交视频生成任务。"""
    try:
        import heygenProviderModule as heygen
        status = heygen.get_status()
        profiles = heygen.list_avatar_profiles()
        ok = bool(status.get("success") and status.get("configured"))
        return {
            "provider": "heygen",
            "success": ok,
            "elapsed_sec": 0,
            "size_kb": 0,
            "video_duration_sec": 0,
            "output": None,
            "error": None if ok else status.get("message") or status.get("error") or "HeyGen API Key 未配置",
            "configured": bool(status.get("configured")),
            "profile_count": profiles.get("count", 0) if profiles.get("success") else 0,
        }
    except Exception as e:
        return {
            "provider": "heygen",
            "success": False,
            "elapsed_sec": 0,
            "error": f"{type(e).__name__}: {e}",
        }


def _find_default_image() -> str | None:
    """找 SadTalker 例子图(临时回退)"""
    examples = sorted(glob.glob(os.path.expanduser("~/SadTalker/examples/source_image/*.png")))
    return examples[0] if examples else None


def _ensure_test_audio(audio_path: str) -> str:
    """确保测试音频存在(不存在就用 TTS 生成一个 5 秒的)"""
    if os.path.exists(audio_path) and os.path.getsize(audio_path) > 1000:
        return audio_path
    try:
        from voiceCloneModule import soundClone
        text = "这是一段数字人测试音频,用于冒烟验证。"
        result = soundClone(
            text=text,
            voice_id="male-qn-qingse",
            model="speech-02-turbo",  # 用 turbo 便宜快
            output_path=audio_path,
        )
        return result["output_path"]
    except Exception as e:
        logger.warning(f"TTS 生成测试音频失败: {e}")
        return None


def _run_one(provider: str, audio: str, image: str, output_dir: str) -> dict:
    """跑一家 provider,返回 {success, output, elapsed, error, cost}"""
    from humanModule import generateDigitalHuman
    result = {
        "provider": provider,
        "audio": audio, "image": image,
        "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    t0 = time.time()
    try:
        r = generateDigitalHuman(
            audio_file=audio,
            video_file=image,  # 兼容图片/视频
            output_dir=output_dir,
            model_version=provider,
        )
        output = r.get("output_file", r.get("outputFile"))
        elapsed = time.time() - t0
        size = os.path.getsize(output) if output and os.path.exists(output) else 0
        result.update({
            "success": bool(output and size > 10000),  # >10KB 算成功
            "output": output,
            "elapsed_sec": round(elapsed, 1),
            "size_kb": round(size / 1024, 1),
            "error": None if (output and size > 10000) else f"输出异常: {output}",
        })
        # 用 ffprobe 看时长
        if output and os.path.exists(output):
            try:
                probe = json.loads(subprocess.run(
                    ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", output],
                    capture_output=True, text=True,
                ).stdout)
                result["video_duration_sec"] = round(float(probe["format"]["duration"]), 2)
            except Exception:
                pass
    except Exception as e:
        result.update({
            "success": False,
            "elapsed_sec": round(time.time() - t0, 1),
            "error": f"{type(e).__name__}: {e}",
        })
        logger.error(f"[{provider}] 失败: {result['error']}")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", default="all",
                        choices=["all", "heygen", "aliyun720", "volcengine_dh", "cloud_gpu", "sadtalker"])
    parser.add_argument("--include-paid-external", action="store_true",
                        help="all 模式下额外跑阿里云/火山/云端 GPU，可能消耗额度或依赖 SSH")
    parser.add_argument("--audio", default="/tmp/qingyu_test_audio.mp3")
    parser.add_argument("--image", default=None, help="数字人图片(默认找 SadTalker 例图)")
    parser.add_argument("--output-dir", default=str(TESTS_DIR / "output"))
    args = parser.parse_args()

    os.makedirs(args.output_dir, exist_ok=True)

    print("=" * 60)
    print("V0.1 数字人 Provider 冒烟测试")
    print("=" * 60)

    # 1. API key 状态
    keys = _db_keys()
    heygen_result = _run_heygen_config_check()
    print("\n=== Provider 可用性 ===")
    print(f"  HeyGen(BYOK):           {'✅ 已配置' if heygen_result['success'] else '❌ 未配置'}"
          f" · profiles={heygen_result.get('profile_count', 0)}")
    print(f"  阿里云万相(aliyun720):  {'✅' if keys['aliyun'] else '❌ DashScope API key 未配'}")
    print(f"  火山引擎(volcengine):   {'🟡 骨架未实现' if keys['volcengine'] else '❌ AK/SK 未配'}")
    print(f"  云端 GPU(cloud_gpu):    {'🟡 需 SSH 登录' if keys['cloud_gpu_ssh'] else '❌ SSH key 不存在'}")

    needs_external_media = args.provider not in ("all", "heygen") or args.include_paid_external

    # 2. 准备素材
    image = None
    audio = None
    if needs_external_media:
        image = args.image or _find_default_image()
        print(f"\n=== 测试素材 ===")
        print(f"  图片: {image or '❌ 未提供'}")
        audio = _ensure_test_audio(args.audio)
        print(f"  音频: {audio or '❌ 未生成'}")

    if needs_external_media and (not image or not audio):
        print("\n❌ 缺少素材,无法冒烟。请提供 --image 和 --audio,或先配 DashScope API key 让 TTS 生成音频。")
        return 1

    # 3. 跑 provider
    results = []
    providers_to_test = []
    if args.provider == "all":
        results.append(heygen_result)
        if args.include_paid_external and keys["aliyun"]:
            providers_to_test.append("aliyun720")
        if args.include_paid_external and keys["volcengine"]:
            providers_to_test.append("volcengine_dh")
        if args.include_paid_external and keys["cloud_gpu_ssh"]:
            providers_to_test.append("cloud_gpu")
        # aliyun480 不单独测,跟 aliyun720 走同一条路径
    elif args.provider == "heygen":
        results.append(heygen_result)
    else:
        providers_to_test = [args.provider]

    if not providers_to_test and not results:
        print("\n❌ 没有可用的 provider。")
        return 1

    if providers_to_test:
        print(f"\n=== 跑 {len(providers_to_test)} 个外部生成 Provider ===\n")
    for p in providers_to_test:
        print(f"── {p} ──")
        r = _run_one(p, audio, image, args.output_dir)
        results.append(r)
        if r["success"]:
            print(f"  ✅ 成功: {r['output']}")
            print(f"     耗时: {r['elapsed_sec']}s  大小: {r['size_kb']}KB  时长: {r.get('video_duration_sec', '?')}s")
        else:
            print(f"  ❌ 失败: {r['error']}")
        print()

    # 4. 报告
    print("=" * 60)
    print("冒烟结果汇总")
    print("=" * 60)
    print(f"{'Provider':<20} {'状态':<6} {'耗时(s)':<10} {'大小(KB)':<10} {'视频时长':<10}")
    print("-" * 60)
    for r in results:
        status = "✅ OK" if r["success"] else "❌ FAIL"
        elapsed = str(r.get("elapsed_sec", "?"))
        size = str(r.get("size_kb", "?"))
        dur = str(r.get("video_duration_sec", "?"))
        print(f"{r['provider']:<20} {status:<6} {elapsed:<10} {size:<10} {dur:<10}")

    # 5. 写入冒烟日志(给 P0-2 选型用)
    log_path = TESTS_DIR / "smoke_results.json"
    with open(log_path, "w", encoding="utf-8") as f:
        json.dump({
            "tested_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "audio": audio, "image": image,
            "results": results,
        }, f, ensure_ascii=False, indent=2)
    print(f"\n详细日志: {log_path}")

    ok = sum(1 for r in results if r["success"])
    print(f"\n通过率: {ok}/{len(results)}")
    return 0 if ok > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
