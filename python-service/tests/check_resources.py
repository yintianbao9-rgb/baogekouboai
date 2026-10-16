"""
资源库健康检查 + 导入工具
=========================

用法:
  python tests/check_resources.py              # 检查所有资源完整性
  python tests/check_resources.py --import     # 把 manifest 导入 projectModule.video_avatars
  python tests/check_resources.py --detail     # 显示每个资源的元数据

资源库位置:../resources/
  - voices/manifest.json
  - avatars/manifest.json
  - backgrounds/manifest.json
  - bgm/manifest.json
  - subtitle-styles/manifest.json
  - cover-templates/manifest.json
  - scripts-templates/manifest.json
  - templates/manifest.json
"""
import os
import sys
import json
import argparse
import logging
from pathlib import Path

TESTS_DIR = Path(__file__).parent
PROJECT_DIR = TESTS_DIR.parent
# 资源库在项目根目录(qingyu-clone/resources/),不在 python-service/resources/
# 因为 package.json 的 build.files 包含 "resources/**/*"
RESOURCES_DIR_CANDIDATES = [
    PROJECT_DIR.parent / "resources",  # qingyu-clone/resources
    PROJECT_DIR / "resources",         # python-service/resources(回退)
]
RESOURCES_DIR = next(
    (p for p in RESOURCES_DIR_CANDIDATES if p.exists()),
    RESOURCES_DIR_CANDIDATES[0],
)
MODULES_DIR = PROJECT_DIR / "modules"
sys.path.insert(0, str(MODULES_DIR))

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger("resource-check")


# ─── 资源类型 → manifest 文件 + 目标文档章节 ─────────
RESOURCE_TYPES = {
    "voices": {"file": "voices/manifest.json", "key": "voices", "min_count": 8, "doc": "第十章第1节"},
    "avatars": {"file": "avatars/manifest.json", "key": "avatars", "min_count": 8, "doc": "第十章第2节"},
    "backgrounds": {"file": "backgrounds/manifest.json", "key": "backgrounds", "min_count": 20, "doc": "第十章第3节"},
    "bgm": {"file": "bgm/manifest.json", "key": "bgm", "min_count": 20, "doc": "第十章第8节"},
    "subtitle-styles": {"file": "subtitle-styles/manifest.json", "key": "styles", "min_count": 12, "doc": "第十章第6节"},
    "cover-templates": {"file": "cover-templates/manifest.json", "key": "templates", "min_count": 20, "doc": "第十章第7节"},
    "scripts-templates": {"file": "scripts-templates/manifest.json", "key": "templates", "min_count": 30, "doc": "第十章第4节"},
    "templates": {"file": "templates/manifest.json", "key": "templates", "min_count": 10, "doc": "第十章第9节"},
}


def check_one(asset_type: str, info: dict) -> dict:
    """检查单个资源类型"""
    path = RESOURCES_DIR / info["file"]
    if not path.exists():
        return {
            "type": asset_type, "doc": info["doc"],
            "manifest_exists": False, "items": 0, "min_count": info["min_count"],
            "status": "❌ manifest 不存在",
        }
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return {
            "type": asset_type, "doc": info["doc"],
            "manifest_exists": True, "items": 0, "min_count": info["min_count"],
            "status": f"❌ JSON 解析失败: {e}",
        }
    items = data.get(info["key"], [])
    missing_files = []
    if asset_type in ("avatars", "backgrounds", "bgm", "voices"):
        for item in items:
            file_key = item.get("file") or item.get("preview_file") or item.get("sample_file")
            if file_key:
                fp = RESOURCES_DIR / asset_type / file_key
                if not fp.exists():
                    missing_files.append(file_key)
    count = len(items)
    ok = count >= info["min_count"] and not missing_files
    status = "✅ 完整" if ok else (
        f"⚠️  缺素材文件: {missing_files[:3]}{'...' if len(missing_files) > 3 else ''}"
        if missing_files else f"⚠️  数量不足 ({count}/{info['min_count']})"
    )
    return {
        "type": asset_type, "doc": info["doc"],
        "manifest_exists": True, "items": count, "min_count": info["min_count"],
        "missing_files": missing_files,
        "status": status,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--import", dest="do_import", action="store_true",
                        help="把 manifest 里的内置资源导入 projectModule.video_avatars")
    parser.add_argument("--detail", action="store_true", help="显示每个资源的元数据")
    args = parser.parse_args()

    print("=" * 70)
    print("资源库健康检查 - 宝哥智能体")
    print("=" * 70)
    print(f"位置: {RESOURCES_DIR}\n")

    results = [check_one(t, info) for t, info in RESOURCE_TYPES.items()]

    # 报告
    print(f"{'资源类型':<20} {'文档':<12} {'数量':<10} {'最低要求':<10} {'状态'}")
    print("-" * 70)
    for r in results:
        print(f"{r['type']:<20} {r['doc']:<12} {r.get('items', 0):<10} {r.get('min_count', '-'):<10} {r['status']}")
    print()

    # 整体评估
    total_min = sum(r["min_count"] for r in results)
    total_have = sum(r.get("items", 0) for r in results)
    print(f"总体进度: {total_have}/{total_min} ({total_have*100//total_min}%)")

    # 详细模式
    if args.detail:
        for t, info in RESOURCE_TYPES.items():
            path = RESOURCES_DIR / info["file"]
            if not path.exists():
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            items = data.get(info["key"], [])
            print(f"\n{'─' * 60}")
            print(f"【{t}】{len(items)} 项")
            print("─" * 60)
            for i, item in enumerate(items, 1):
                name = item.get("name", item.get("id", "?"))
                print(f"  {i:2d}. {name:<24} (id: {item.get('id', '?')})")

    # 导入模式
    if args.do_import:
        import projectModule as pm
        print("\n" + "=" * 70)
        print("导入 manifest 到 projectModule.video_avatars(仅数字人)")
        print("=" * 70)

        avatar_path = RESOURCES_DIR / RESOURCE_TYPES["avatars"]["file"]
        if not avatar_path.exists():
            print("❌ avatars/manifest.json 不存在")
            return 1
        data = json.loads(avatar_path.read_text(encoding="utf-8"))
        avatars = data.get("avatars", [])
        ok_count = 0
        for av in avatars:
            try:
                r = pm.saveAvatar(
                    name=av["name"],
                    avatar_type=av.get("type", "builtin"),
                    preview_url=av.get("preview_file", ""),
                    file_path=str(RESOURCES_DIR / "avatars" / av.get("preview_file", "")),
                    supports_transparent=av.get("supports_transparent", False),
                    recommended_voice_ids=av.get("recommended_voice_ids", []),
                    recommended_backgrounds=av.get("recommended_backgrounds", []),
                    recommended_subtitle_styles=av.get("recommended_subtitle_styles", []),
                    tags=av.get("tags", []),
                    industry=av.get("industry", ""),
                    is_builtin=True,
                )
                print(f"  ✅ {av['name']} → {r['id']}")
                ok_count += 1
            except Exception as e:
                print(f"  ❌ {av.get('name', '?')}: {e}")
        print(f"\n导入 {ok_count}/{len(avatars)} 个数字人")

    return 0


if __name__ == "__main__":
    sys.exit(main())
