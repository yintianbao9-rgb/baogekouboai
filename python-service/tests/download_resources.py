"""
资源下载助手
============

为 backgrounds / bgm 资源生成搜索 URL 和 curl 命令,避免 API key / 限速问题。
你复制粘贴到终端就能下载。

支持来源:
  - Pexels(免版权,无需 API key 即可下载)
  - Pixabay(免版权,推荐 BGM)
  - 爱给网(国内,中文友好)

运行:cd python-service && source venv/bin/activate && python tests/download_resources.py
     python tests/download_resources.py --type backgrounds
     python tests/download_resources.py --type bgm
     python tests/download_resources.py --copy  # 复制到剪贴板(macOS)

参数:
  --type backgrounds|bgm|all    资源类型
  --copy                        复制到剪贴板
  --shell                       输出 shell 脚本(可重定向到 .sh 跑)
"""
import os
import sys
import json
import argparse
import logging
import subprocess
import platform
from pathlib import Path
from urllib.parse import quote

TESTS_DIR = Path(__file__).parent
PROJECT_DIR = TESTS_DIR.parent
RESOURCES_DIR = PROJECT_DIR.parent / "resources"

logging.basicConfig(level=logging.WARNING)


# ─── 搜索关键词映射 ─────────────────────────────────
BG_KEYWORDS = {
    "bg_office_modern": ["modern office", "办公室 现代", "office workspace"],
    "bg_livestream_knowledge": ["knowledge livestream", "知识直播间 教学", "online teaching background"],
    "bg_livestream_ecom": ["ecommerce livestream", "电商直播间", "shopping live background"],
    "bg_classroom": ["classroom", "教室 培训", "education background"],
    "bg_ecommerce": ["product display", "电商 产品展示", "ecommerce studio"],
    "bg_tech_data": ["data visualization", "科技 数据大屏", "AI dashboard"],
    "bg_lifestyle": ["lifestyle vlog", "生活方式", "cozy home background"],
    "bg_office_boss": ["executive office", "老板办公室", "CEO office"],
    "bg_street": ["city street", "街景 城市", "urban background"],
    "bg_restaurant": ["restaurant interior", "餐厅", "cafe background"],
    "bg_exhibition": ["exhibition hall", "展厅", "showroom"],
    "bg_minimal_white": ["minimal white background", "极简 白色", "clean background"],
}

BGM_KEYWORDS = {
    "bgm_light_upbeat": ["upbeat happy", "轻快 节奏", "energetic positive"],
    "bgm_business_tech": ["corporate technology", "商务 科技", "business presentation"],
    "bgm_emotional_narrative": ["emotional piano", "情绪 叙事", "cinematic inspiring"],
    "bgm_ecom_promo": ["promotional upbeat", "电商 促销", "exciting sale"],
    "bgm_knowledge_course": ["calm study", "知识 课程", "background music focus"],
    "bgm_lifestyle_warm": ["warm lifestyle", "温柔 生活", "vlog background"],
    "bgm_suspense": ["suspense tension", "紧张 悬念", "thriller background"],
    "bgm_livestream": ["livestream energetic", "直播 带货", "live commerce music"],
    "bgm_tool_review": ["tech review", "工具 测评", "product review background"],
}


def pexels_url(keyword: str, type: str = "image") -> str:
    """生成 Pexels 搜索 URL"""
    base = "https://www.pexels.com/search" if type == "image" else "https://www.pexels.com/search/music/"
    return f"{base}/{quote(keyword)}/"


def pixabay_url(keyword: str, type: str = "image") -> str:
    """生成 Pixabay 搜索 URL"""
    base = "https://pixabay.com/images/search/" if type == "image" else "https://pixabay.com/music/search/"
    return f"{base}{quote(keyword)}/"


def aigei_url(keyword: str) -> str:
    """生成爱给网搜索 URL(国内,中文友好,主要给 BGM)"""
    return f"https://www.aigei.com/s/?q={quote(keyword)}&type=music"


def load_manifest(type_name: str) -> list:
    """读 manifest,返回 item 列表"""
    mapping = {
        "backgrounds": ("backgrounds/manifest.json", "backgrounds"),
        "bgm": ("bgm/manifest.json", "bgm"),
    }
    if type_name not in mapping:
        return []
    path, key = mapping[type_name]
    full = RESOURCES_DIR / path
    if not full.exists():
        return []
    data = json.loads(full.read_text(encoding="utf-8"))
    return data.get(key, [])


def generate_search_plan(type_name: str) -> list:
    """生成下载计划"""
    items = load_manifest(type_name)
    plan = []
    for item in items:
        item_id = item.get("id", "")
        if type_name == "backgrounds":
            # 跳过 color 类型
            if item.get("type") == "color":
                continue
            keywords = BG_KEYWORDS.get(item_id, [item.get("name", item_id)])
            plan.append({
                "id": item_id,
                "name": item.get("name", item_id),
                "file": item.get("file", f"{item_id}.jpg"),
                "type": "image",
                "keywords": keywords,
                "urls": {
                    "Pexels": pexels_url(keywords[0], "image"),
                    "Pixabay": pixabay_url(keywords[0], "image"),
                },
            })
        else:  # bgm
            keywords = BGM_KEYWORDS.get(item_id, [item.get("name", item_id)])
            plan.append({
                "id": item_id,
                "name": item.get("name", item_id),
                "file": item.get("file", f"{item_id}.mp3"),
                "type": "audio",
                "keywords": keywords,
                "urls": {
                    "Pexels Music": pexels_url(keywords[0], "music"),
                    "Pixabay Music": pixabay_url(keywords[0], "music"),
                    "爱给网(国内)": aigei_url(keywords[0]),
                },
            })
    return plan


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--type", default="all", choices=["all", "backgrounds", "bgm"])
    parser.add_argument("--copy", action="store_true", help="复制到剪贴板")
    parser.add_argument("--shell", action="store_true", help="输出 shell 脚本")
    args = parser.parse_args()

    types = ["backgrounds", "bgm"] if args.type == "all" else [args.type]

    all_plan = []
    for t in types:
        all_plan.extend(generate_search_plan(t))

    if not all_plan:
        print("没有需要下载的资源(可能都是 color 类型)")
        return 0

    print("=" * 70)
    print(f"📥 资源下载计划 - {len(all_plan)} 项")
    print("=" * 70)
    print(f"输出目录: {RESOURCES_DIR}\n")

    if args.shell:
        # 输出可执行的 shell 脚本
        print("#!/bin/bash")
        print(f"# 资源下载脚本 - {len(all_plan)} 项")
        print(f"# 目标目录: {RESOURCES_DIR}/{{backgrounds,bgm}}/\n")
        print("set -e")
        for item in all_plan:
            target_dir = "backgrounds" if item["type"] == "image" else "bgm"
            print(f"# {item['name']} → {item['file']}")
            print(f"# 搜索关键词: {', '.join(item['keywords'])}")
            for source, url in item["urls"].items():
                print(f"# {source}: {url}")
            print(f"echo '请手动下载: {item['file']}'")
            print(f"# 放入: {RESOURCES_DIR}/{target_dir}/{item['file']}")
            print()
        return 0

    # 默认模式:打印 URL 列表
    output_lines = []
    for item in all_plan:
        target_dir = "backgrounds" if item["type"] == "image" else "bgm"
        target_path = RESOURCES_DIR / target_dir / item["file"]
        exists = "✅ 已存在" if target_path.exists() else "❌ 待下载"

        print(f"📌 {item['name']} ({item['id']})")
        print(f"   目标: {target_path.relative_to(RESOURCES_DIR.parent)}")
        print(f"   状态: {exists}")
        print(f"   关键词: {', '.join(item['keywords'][:3])}")
        for source, url in item["urls"].items():
            print(f"   🔗 {source:<15} {url}")
        print()
        output_lines.append(f"=== {item['name']} ===\n" + "\n".join(
            f"{s}: {u}" for s, u in item["urls"].items()
        ))

    if args.copy and platform.system() == "Darwin":
        try:
            subprocess.run(["pbcopy"], input="\n\n".join(output_lines).encode(), check=True)
            print(f"\n✅ 已复制 {len(all_plan)} 项的 URL 到剪贴板")
        except Exception as e:
            print(f"\n❌ 复制失败: {e}")

    # 提示
    print("=" * 70)
    print("💡 提示:")
    print("  - Pexels:免版权商用,无需署名,直接下原图")
    print("  - Pixabay:免版权,部分需署名 CC0")
    print("  - 爱给网:中文搜索,CC0,国内下载快")
    print("  - 文件名要严格按 manifest 的 file 字段")
    print(f"  - 完成后跑: python tests/check_resources.py 验证")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
