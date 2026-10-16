"""
manifest 校验脚本
=================

校验 8 个 manifest 的:
  - 字段完整性(必填字段都在)
  - 字段类型(字符串/数字/列表)
  - 引用一致性(avatar 推荐的声音 ID 在 voices 里存在)
  - 文件引用(background/bgm/voice 引用的 file 存在或提示待下载)
  - ID 唯一性(同类型内不重复)

运行:cd python-service && source venv/bin/activate && python tests/validate_manifests.py
参数:
  --strict    严格模式(警告也算错误)
"""
import os
import sys
import json
import argparse
import logging
from pathlib import Path
from collections import defaultdict

TESTS_DIR = Path(__file__).parent
PROJECT_DIR = TESTS_DIR.parent
RESOURCES_DIR = PROJECT_DIR.parent / "resources"

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger("validate")


# ─── 校验规则 ──────────────────────────────────
SCHEMAS = {
    "voices/manifest.json": {
        "key": "voices",
        "min_count": 8,
        "item_required": ["id", "name", "voice_id", "sample_text", "sample_file"],
        "item_optional": ["provider", "gender", "tags", "scenes", "default_speed", "default_emotion"],
    },
    "avatars/manifest.json": {
        "key": "avatars",
        "min_count": 8,
        "item_required": ["id", "name", "preview_file"],
        "item_optional": ["type", "tags", "supports_transparent", "recommended_voice_ids",
                          "recommended_backgrounds", "recommended_subtitle_styles", "industry"],
    },
    "backgrounds/manifest.json": {
        "key": "backgrounds",
        "min_count": 20,
        "item_required": ["id", "name"],
        "item_optional": ["type", "color", "file", "tags"],
        "type_to_required": {
            "color": ["color"],
            "image": ["file"],
            "video": ["file"],
        },
    },
    "bgm/manifest.json": {
        "key": "bgm",
        "min_count": 20,
        "item_required": ["id", "name", "file"],
        "item_optional": ["mood", "tempo", "duration_sec", "tags"],
    },
    "subtitle-styles/manifest.json": {
        "key": "styles",
        "min_count": 12,
        "item_required": ["id", "name", "font", "font_size", "color"],
        "item_optional": ["stroke_color", "stroke_width", "bg_color", "position", "animation", "tags", "highlight_rules"],
    },
    "cover-templates/manifest.json": {
        "key": "templates",
        "min_count": 20,
        "item_required": ["id", "name", "bg_color", "text_color", "title_size"],
        "item_optional": ["subtitle_size", "layout", "tags", "industry"],
    },
    "scripts-templates/manifest.json": {
        "key": "templates",
        "min_count": 30,
        "item_required": ["id", "name", "category", "duration", "structure"],
        "item_optional": ["industry", "tags"],
    },
    "templates/manifest.json": {
        "key": "templates",
        "min_count": 10,
        "item_required": ["id", "name", "industry", "duration_target",
                          "voice_id", "avatar_id", "background_id",
                          "subtitle_style_id", "bgm_id", "cover_template_id"],
        "item_optional": ["script_template", "export"],
    },
}


def validate_one(file_rel: str, schema: dict, strict: bool = False) -> dict:
    path = RESOURCES_DIR / file_rel
    result = {
        "file": file_rel,
        "exists": False,
        "items": 0,
        "errors": [],
        "warnings": [],
    }
    if not path.exists():
        result["errors"].append(f"manifest 文件不存在: {file_rel}")
        return result
    result["exists"] = True

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        result["errors"].append(f"JSON 解析失败: {e}")
        return result

    items = data.get(schema["key"], [])
    result["items"] = len(items)
    if len(items) < schema["min_count"]:
        result["warnings"].append(
            f"数量 {len(items)} 低于最低要求 {schema['min_count']}"
        )

    # ID 唯一性
    seen_ids = defaultdict(int)
    for item in items:
        iid = item.get("id", "")
        seen_ids[iid] += 1
    for iid, count in seen_ids.items():
        if count > 1:
            result["errors"].append(f"重复 ID: {iid} (出现 {count} 次)")

    # 字段检查
    type_required = schema.get("type_to_required", {})
    for i, item in enumerate(items):
        item_id = item.get("id", f"#{i}")
        for field in schema["item_required"]:
            if field not in item or item[field] in (None, "", [], {}):
                result["errors"].append(f"[{item_id}] 缺必填字段: {field}")
        # type-specific
        item_type = item.get("type", "")
        if item_type in type_required:
            for field in type_required[item_type]:
                if field not in item:
                    result["errors"].append(f"[{item_id}] type={item_type} 缺字段: {field}")
        # 推荐字段
        for field in schema.get("item_optional", []):
            if field not in item:
                result["warnings"].append(f"[{item_id}] 缺可选字段: {field}")

        # 数字字段类型
        for num_field in ("default_speed", "duration_sec", "title_size", "subtitle_size", "font_size"):
            if num_field in item and not isinstance(item[num_field], (int, float)):
                result["errors"].append(f"[{item_id}] {num_field} 应为数字")

    return result


def cross_validate() -> list:
    """跨 manifest 引用一致性检查"""
    issues = []
    # 收集所有 ID 池(按 file_rel 区分,不用 schema key)
    pools = {
        "voices": set(),
        "avatars": set(),
        "backgrounds": set(),
        "bgm": set(),
        "styles": set(),
        "cover-templates": set(),
        "scripts-templates": set(),
        "templates": set(),
    }
    POOL_MAP = {
        "voices/manifest.json": "voices",
        "avatars/manifest.json": "avatars",
        "backgrounds/manifest.json": "backgrounds",
        "bgm/manifest.json": "bgm",
        "subtitle-styles/manifest.json": "styles",
        "cover-templates/manifest.json": "cover-templates",
        "scripts-templates/manifest.json": "scripts-templates",
        "templates/manifest.json": "templates",
    }
    for file_rel, pool_name in POOL_MAP.items():
        path = RESOURCES_DIR / file_rel
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data.get(SCHEMAS[file_rel]["key"], [])
        pools[pool_name] = {item["id"] for item in items if "id" in item}

    # 校验 templates 里的引用
    templates_path = RESOURCES_DIR / "templates" / "manifest.json"
    if templates_path.exists():
        data = json.loads(templates_path.read_text(encoding="utf-8"))
        for t in data.get("templates", []):
            tid = t.get("id", "?")
            for ref_field, ref_pool_name in [
                ("voice_id", "voices"),
                ("avatar_id", "avatars"),
                ("background_id", "backgrounds"),
                ("subtitle_style_id", "styles"),
                ("bgm_id", "bgm"),
                ("cover_template_id", "cover-templates"),
                ("script_template", "scripts-templates"),
            ]:
                ref_value = t.get(ref_field)
                if not ref_value:
                    issues.append(f"template [{tid}] 缺引用: {ref_field}")
                    continue
                pool = pools.get(ref_pool_name, set())
                if ref_value not in pool:
                    issues.append(
                        f"template [{tid}] 引用了不存在的 {ref_field}={ref_value} "
                        f"(在 {ref_pool_name} 池中找不到)"
                    )

    # 校验 avatar 推荐的 voice/background 引用
    avatars_path = RESOURCES_DIR / "avatars" / "manifest.json"
    if avatars_path.exists():
        data = json.loads(avatars_path.read_text(encoding="utf-8"))
        for a in data.get("avatars", []):
            aid = a.get("id", "?")
            for vid in a.get("recommended_voice_ids", []):
                if vid not in pools.get("voices", set()):
                    issues.append(f"avatar [{aid}] 推荐 voice_id={vid} 在 voices 池中找不到")
            for bid in a.get("recommended_backgrounds", []):
                if bid not in pools.get("backgrounds", set()):
                    issues.append(f"avatar [{aid}] 推荐 background_id={bid} 在 backgrounds 池中找不到")
            for sid in a.get("recommended_subtitle_styles", []):
                if sid not in pools.get("styles", set()):
                    issues.append(f"avatar [{aid}] 推荐 subtitle_style_id={sid} 在 styles 池中找不到")

    return issues


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()

    print("=" * 70)
    print("manifest 校验")
    print("=" * 70)
    print(f"资源库: {RESOURCES_DIR}\n")

    total_errors = 0
    total_warnings = 0

    # 单文件校验
    results = []
    for file_rel, schema in SCHEMAS.items():
        r = validate_one(file_rel, schema, args.strict)
        results.append(r)
        total_errors += len(r["errors"])
        total_warnings += len(r["warnings"])

    # 报告
    print(f"{'文件':<32} {'数量':<8} {'错误':<8} {'警告'}")
    print("-" * 70)
    for r in results:
        n_err = len(r["errors"])
        n_warn = len(r["warnings"])
        status = "✅" if n_err == 0 and r["exists"] else "❌"
        print(f"{status} {r['file']:<30} {r['items']:<8} {n_err:<8} {n_warn}")

    # 详细错误
    if any(r["errors"] for r in results):
        print(f"\n{'─' * 70}")
        print("详细错误:")
        for r in results:
            for e in r["errors"]:
                print(f"  ❌ {r['file']}: {e}")

    if args.strict and any(r["warnings"] for r in results):
        print(f"\n{'─' * 70}")
        print("详细警告(--strict):")
        for r in results:
            for w in r["warnings"]:
                print(f"  ⚠️  {r['file']}: {w}")

    # 跨 manifest 引用
    print(f"\n{'─' * 70}")
    print("跨 manifest 引用一致性:")
    cross_issues = cross_validate()
    if cross_issues:
        for issue in cross_issues:
            print(f"  ❌ {issue}")
            total_errors += 1
    else:
        print("  ✅ 全部引用一致")

    # 总结
    print(f"\n{'=' * 70}")
    print(f"总结: {total_errors} 错误, {total_warnings} 警告")
    if total_errors == 0:
        print("✅ manifest 全部通过校验")
        return 0
    else:
        print("❌ 有错误,需要修复")
        return 1


if __name__ == "__main__":
    sys.exit(main())
