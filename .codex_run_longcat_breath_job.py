import json
import logging
import os
import sys
import time
import traceback

os.environ["PATH"] = (
    "/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:"
    + os.environ.get("PATH", "")
)

sys.path.insert(0, "/Users/a111/qingyu-clone/python-service")

from modules.humanModule import generateDigitalHuman


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    out_dir = sys.argv[1]
    os.makedirs(out_dir, exist_ok=True)
    result_path = os.path.join(out_dir, "result.json")
    try:
        res = generateDigitalHuman(
            audio_file="/var/folders/xh/kdfkxq4s1g54lfhqk320p_h40000gn/T/douyin_baoge_full_tts.mp3",
            video_file="/tmp/douyin_avatar_ref_vertical_512x768.png",
            output_dir=out_dir,
            model_version="longcat_cloud",
        )
        data = {"ok": True, "result": res, "finished_at": time.time()}
    except Exception as e:
        data = {
            "ok": False,
            "error": str(e),
            "traceback": traceback.format_exc(),
            "finished_at": time.time(),
        }
    with open(result_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(json.dumps(data, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
