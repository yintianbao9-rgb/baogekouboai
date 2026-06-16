"""
阿里通义 S2V 冒烟测试 - 10 分钟跑通验证

用法:
    cd /Users/a111/qingyu-clone/python-service
    source venv/bin/activate
    python ../tests/test_aliyun_s2v.py
"""
import os
import sys
import sqlite3
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/modules")

DB = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")


def get_api_key():
    if os.environ.get("DASHSCOPE_API_KEY"):
        return os.environ["DASHSCOPE_API_KEY"]
    try:
        conn = sqlite3.connect(DB)
        row = conn.execute("SELECT value FROM config WHERE key='aliyun_api_key'").fetchone()
        conn.close()
        return row[0] if row else None
    except Exception as e:
        print(f"❌ 读 DB 失败: {e}")
        return None


def main():
    print("=" * 60)
    print("🚀 阿里通义万相 S2V 冒烟测试")
    print("=" * 60)

    # 1. 检查 API key
    print("\n[1/5] 检查 API key...")
    api_key = get_api_key()
    if not api_key:
        print("❌ 未找到 aliyun_api_key")
        print("  → 打开 qingyu-clone → 设置 → 阿里云 → 填 API Key")
        return
    masked = api_key[:8] + "..." + api_key[-4:]
    print(f"✅ 找到 API key: {masked}")

    # 2. 检查网络
    print("\n[2/5] 测试 DashScope 连通...")
    try:
        r = requests.get("https://dashscope.aliyuncs.com", timeout=10)
        print(f"✅ DashScope 可达 (HTTP {r.status_code})")
    except Exception as e:
        print(f"❌ DashScope 不可达: {e}")
        return

    # 3. 测试获取 file list（验证 key 有效性）
    print("\n[3/5] 验证 API key 有效性...")
    try:
        r = requests.get(
            "https://dashscope.aliyuncs.com/api/v1/files?page_no=1&page_size=1",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=10,
        )
        if r.status_code == 200:
            print(f"✅ API key 有效（可访问 files 接口）")
        elif r.status_code == 401:
            print(f"❌ API key 无效（401）")
            return
        else:
            print(f"⚠️ HTTP {r.status_code}: {r.text[:200]}")
    except Exception as e:
        print(f"❌ 请求失败: {e}")
        return

    # 4. 找测试素材
    print("\n[4/5] 查找测试素材...")
    test_image = None
    test_audio = None

    sadtalker_dir = os.path.expanduser("~/SadTalker/examples/source_image")
    if os.path.exists(sadtalker_dir):
        pngs = [f for f in os.listdir(sadtalker_dir) if f.endswith(".png")]
        if pngs:
            test_image = os.path.join(sadtalker_dir, pngs[0])
    if not test_image:
        test_image = "/Users/a111/qingyu-clone/resources/assets/default_avatar.png"

    audio_candidates = [
        os.path.expanduser("~/Music/test_tts.mp3"),
        "/tmp/test_audio.wav",
    ]
    for a in audio_candidates:
        if os.path.exists(a):
            test_audio = a
            break

    if not test_image or not os.path.exists(test_image):
        print(f"❌ 找不到测试图片: {test_image}")
        print("  → 准备一张清晰的正面人脸照放 SadTalker/examples/source_image/")
        return
    if not test_audio or not os.path.exists(test_audio):
        print(f"❌ 找不到测试音频")
        print("  → 准备一段 10-20 秒的 wav/mp3 放 ~/Music/test_tts.mp3")
        return

    print(f"✅ 图片: {test_image}")
    print(f"✅ 音频: {test_audio}")

    # 5. 实际提交
    print("\n[5/5] 提交 S2V 任务（480P, 应该 60 秒内出）...")
    try:
        from humanModule import generateDigitalHuman
        result = generateDigitalHuman(
            audio_file=test_audio,
            video_file=test_image,
            output_dir="/tmp/aliyun_dh_test",
            model_version="aliyun480",
        )
        print(f"\n✅ 生成成功: {result['output_file']}")
        print(f"   文件大小: {os.path.getsize(result['output_file']) / 1024:.0f} KB")
    except Exception as e:
        print(f"❌ 生成失败: {e}")
        return

    print("\n" + "=" * 60)
    print("🎉 测试通过！可以开始接客户了")
    print("=" * 60)


if __name__ == "__main__":
    main()
