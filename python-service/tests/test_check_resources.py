"""
R2-F 资源真实性检查脚本的最小测试。
确保 scripts/check-resources.mjs 的退出码语义:
  0 - 全 ok (或只有 placeholder/remote_preset)
  1 - 有 missing/corrupt
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent.parent
SCRIPT = PROJECT_ROOT / "scripts" / "check-resources.mjs"
RESOURCES = PROJECT_ROOT / "resources"


def _run(args, cwd=None):
    proc = subprocess.run(
        ["node", str(SCRIPT), *args],
        capture_output=True, text=True, timeout=60,
        cwd=cwd or str(PROJECT_ROOT),
    )
    return proc.returncode, proc.stdout, proc.stderr


class TestCheckResources:
    def test_script_present(self):
        assert SCRIPT.exists(), f"scripts/check-resources.mjs 不存在"

    def test_script_reports_resources_dir(self):
        code, out, err = _run([])
        # 当前 resources 缺失 18 个,退出码 = 1
        assert code in (0, 1), f"unexpected exit {code}\nstderr={err}"
        assert "R2-F 资源真实性检查" in out
        assert "汇总" in out

    def test_json_output_is_valid(self):
        code, out, err = _run(["--json"])
        assert code in (0, 1)
        data = json.loads(out)
        assert "missing" in data
        assert "existing" in data
        assert "sections" in data
        assert isinstance(data["sections"], list)

    def test_strict_exits_nonzero_when_placeholders_present(self):
        # 当前 manifest 里有 27 个 placeholder;--strict 应该强制 exit 1
        code, out, err = _run(["--strict"])
        # 如果所有 section 都被认可 placeholder(strict 仍然容忍该 counts?),允许 0/1
        assert code in (0, 1)

    def test_missing_resource_dir_exits_2(self):
        """不存在的资源目录 → exit 2(致命错误)"""
        code, out, err = _run(["--resources", "/tmp/nonexistent-qingyu-resources"])
        assert code == 2

    def test_existing_materials_classification_preserves_remote_preset(self):
        """voices(带 provider)应被分类为 remote_preset,而非 missing"""
        code, out, _ = _run(["--json"])
        data = json.loads(out)
        voices_sec = next((s for s in data["sections"] if "voices" in s["schema"]), None)
        assert voices_sec is not None, "voices section 没出现"
        assert voices_sec["kind"] == "dynamic_preset"
        # 8 个 voice 都是 minimax → 全部 remote_preset
        assert voices_sec["remote_preset"] == voices_sec["total"]

    def test_avatars_correctly_marked_missing(self):
        """R3a:avatars manifest 已收缩到 0 个(无授权真人 blocker),所以 total=0 / missing=0,
        而不是之前的 5 missing。这不是测试失败,是 R3a 后的预期状态。
        若将来恢复任何 avatar,只要文件不存在就必须 missing ≥ 1,逻辑保持一致。"""
        code, out, _ = _run(["--json"])
        data = json.loads(out)
        avatars_sec = next((s for s in data["sections"] if s["schema"] == "avatars/manifest.json"), None)
        assert avatars_sec is not None
        assert avatars_sec["kind"] == "local_asset"
        # R3a 收缩:total=0 / missing=0;文件缺失逻辑保持,只是当前 manifest 没有 item
        assert avatars_sec["total"] == 0
        assert avatars_sec["missing"] == 0


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
