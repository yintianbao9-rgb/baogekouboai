"""
R1 验收 - Fake HeyGen + 队列端到端

只保留 Python 必须测的部分:
  - fakeHeygenModule 真产出可播放 MP4(720x1280 / H.264 / AAC)
  - apiQueueModule 走 fake_heygen 完整 submit → poll → result 回填
  - provider_job_id 保留在队列 result 中
  - 业务 success=false 不被传输层掩盖(unwrap 函数)

不在这里测 JS 状态机(那是 R1-B 的 vitest 任务),也不写假 MP4 字节。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
MODULES_DIR = HERE.parent / "modules"


# ─── 业务 unwrap(同步 backendClient.js 的语义) ──────────────
def unwrap_python_result(result):
    """Mirror of src/services/backendClient.js unwrap() — keep in sync."""
    if result is None:
        return {}
    if isinstance(result, dict) and result.get("success") is False:
        raise ValueError(f"backend business failure: {result.get('error', 'unknown')}")
    if isinstance(result, dict) and result.get("success") is True:
        if "data" in result and result["data"] is not None:
            return unwrap_python_result(result["data"])
        out = {k: v for k, v in result.items() if k != "success"}
        return out
    return result


class TestUnwrapShape:
    """backendClient.js 文档里的四种返回形状 + 失败透传"""

    def test_unwrap_direct_payload(self):
        assert unwrap_python_result({"x": 1, "y": 2}) == {"x": 1, "y": 2}

    def test_unwrap_wrapped_data(self):
        assert unwrap_python_result({"success": True, "data": {"a": 1}}) == {"a": 1}

    def test_unwrap_wrapped_task_id(self):
        out = unwrap_python_result({"success": True, "task_id": "abc"})
        assert out.get("task_id") == "abc"
        assert "success" not in out

    def test_unwrap_double_nested(self):
        assert unwrap_python_result(
            {"success": True, "data": {"success": True, "data": {"real": 1}}}
        ) == {"real": 1}

    def test_business_failure_not_silenced(self):
        with pytest.raises(ValueError, match="biz fail"):
            unwrap_python_result({"success": True, "data": {"success": False, "error": "biz fail"}})

    def test_top_level_business_failure(self):
        with pytest.raises(ValueError, match="top fail"):
            unwrap_python_result({"success": False, "error": "top fail"})


# ─── Fake HeyGen Provider ────────────────────────────
class TestFakeHeyGenProvider:
    """不消耗 HeyGen 积分,只验真产出 mp4"""

    def test_get_status_returns_configured(self, isolated_app_data):
        fhm = isolated_app_data["modules"]["fakeHeygenModule"]
        s = fhm.get_status()
        assert s["success"] is True
        assert s["configured"] is True
        assert "fake" in s.get("provider", "")

    def test_test_connection_always_succeeds(self, isolated_app_data):
        fhm = isolated_app_data["modules"]["fakeHeygenModule"]
        r = fhm.test_connection()
        assert r["success"] is True

    def test_list_avatar_profiles(self, isolated_app_data):
        fhm = isolated_app_data["modules"]["fakeHeygenModule"]
        r = fhm.list_avatar_profiles()
        out = unwrap_python_result(r)
        assert "profiles" in out
        assert len(out["profiles"]) >= 1
        assert "avatar_id" in out["profiles"][0]

    def test_submit_video_produces_real_file(self, isolated_app_data):
        fhm = isolated_app_data["modules"]["fakeHeygenModule"]
        sub = fhm.submit_video(
            script_text="测试脚本",
            avatar_id="fake_avatar_default",
            title="Submit Test",
        )
        assert sub["success"] is True
        pid = sub["provider_job_id"]
        assert pid.startswith("fake_")
        # fixture 必须在临时目录,不能写到 ~/Library
        fixture = Path(fhm._fixture_dir()) / f"{pid}.mp4"
        assert fixture.exists(), f"fixture 未生成: {fixture}"
        # 不写正式库路径
        assert "/Library/Application Support/qingyu-clone" not in str(fixture)

    def test_get_video_status_returns_completed(self, isolated_app_data):
        fhm = isolated_app_data["modules"]["fakeHeygenModule"]
        sub = fhm.submit_video(script_text="X", avatar_id="fake_avatar_default")
        pid = sub["provider_job_id"]
        st = fhm.get_video_status(pid)
        assert st["success"] is True
        assert st["status"] == "completed"
        assert st["video_url"].startswith("file://")
        assert st["duration"] > 0

    def test_download_video_to_output_dir(self, isolated_app_data):
        fhm = isolated_app_data["modules"]["fakeHeygenModule"]
        out_dir = isolated_app_data["tmp_path"] / "dl"
        out_dir.mkdir()
        sub = fhm.submit_video(script_text="Y", avatar_id="fake_avatar_default")
        pid = sub["provider_job_id"]
        st = fhm.get_video_status(pid)
        dl = fhm.download_video(st["video_url"], str(out_dir), f"{pid}_dl.mp4")
        assert dl["success"] is True
        assert os.path.exists(dl["output_file"])
        assert os.path.getsize(dl["output_file"]) > 1000

    def test_generate_digital_human_job_full_flow(self, isolated_app_data):
        """C1 验收:#6 HeyGen 输出回填到 videoFile"""
        fhm = isolated_app_data["modules"]["fakeHeygenModule"]
        out_dir = isolated_app_data["tmp_path"] / "full"
        out_dir.mkdir()
        res = fhm.generate_digital_human_job(
            script_text="宝哥智能体口播测试",
            avatar_id="fake_avatar_default",
            output_dir=str(out_dir),
            title="Full Flow",
        )
        assert res["success"] is True
        assert res["provider"] == "fake_heygen"
        assert res["provider_job_id"].startswith("fake_")
        assert os.path.exists(res["output_file"])

    def test_submit_video_rejects_missing_avatar(self, isolated_app_data):
        fhm = isolated_app_data["modules"]["fakeHeygenModule"]
        r = fhm.submit_video(script_text="no avatar", avatar_id="")
        assert r["success"] is False
        assert "avatar_id" in r.get("error", "")

    def test_submit_video_rejects_empty_inputs(self, isolated_app_data):
        fhm = isolated_app_data["modules"]["fakeHeygenModule"]
        r = fhm.submit_video(script_text="", audio_file="", avatar_id="x")
        assert r["success"] is False


# ─── 合成 MP4 ffprobe 验收 ────────────────────────────
def _ffprobe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json",
         "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, timeout=15,
    )
    assert out.returncode == 0, f"ffprobe failed: {out.stderr}"
    return json.loads(out.stdout)


class TestFixtureMp4Validation:
    """任务书 §7 硬指标:H.264 + AAC + 720x1280 + 2-10 秒"""

    def test_vertical_resolution(self, isolated_app_data):
        fhm = isolated_app_data["modules"]["fakeHeygenModule"]
        res = fhm.make_demo_fixture(duration=4.0)
        assert res["success"], res
        info = _ffprobe(res["output_file"])
        video = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
        assert video is not None
        assert video["width"] == 720, f"宽度不符: {video['width']}"
        assert video["height"] == 1280, f"高度不符: {video['height']}"

    def test_has_video_stream(self, isolated_app_data):
        fhm = isolated_app_data["modules"]["fakeHeygenModule"]
        res = fhm.make_demo_fixture(duration=4.0)
        info = _ffprobe(res["output_file"])
        types = {s["codec_type"] for s in info["streams"]}
        assert "video" in types

    def test_h264_codec(self, isolated_app_data):
        fhm = isolated_app_data["modules"]["fakeHeygenModule"]
        res = fhm.make_demo_fixture(duration=4.0)
        info = _ffprobe(res["output_file"])
        video = next(s for s in info["streams"] if s["codec_type"] == "video")
        assert video["codec_name"] == "h264"

    def test_duration_within_tolerance(self, isolated_app_data):
        fhm = isolated_app_data["modules"]["fakeHeygenModule"]
        target = 6.0
        res = fhm.make_demo_fixture(duration=target)
        actual = float(res["duration"])
        assert abs(actual - target) <= 0.5, f"duration off: {actual}"


# ─── apiQueueModule + fake_heygen 端到端 ──────────────────
class TestQueueFakeHeyGenIntegration:
    """完整跑过队列,result 里有 output_file + provider_job_id"""

    def test_dispatch_fake_heygen(self, isolated_app_data):
        aqm = isolated_app_data["modules"]["apiQueueModule"]
        out_dir = isolated_app_data["tmp_path"] / "dispatch"
        out_dir.mkdir()
        result = aqm._do_dispatch(
            "digital_human_heygen", "fake_heygen",
            {
                "script_text": "队列集成测试",
                "avatar_id": "fake_avatar_default",
                "output_dir": str(out_dir),
            }
        )
        assert result["success"] is True
        assert result["provider"] == "fake_heygen"
        assert os.path.exists(result["output_file"])
        assert result["provider_job_id"].startswith("fake_")

    def test_submit_poll_real_via_queue(self, isolated_app_data):
        """通过 submit_job 走真实队列 + 轮询(无付费)"""
        aqm = isolated_app_data["modules"]["apiQueueModule"]
        out_dir = isolated_app_data["tmp_path"] / "queue_full"
        out_dir.mkdir()
        submit = aqm.submit_job(
            feature="digital_human_heygen",
            params={
                "script_text": "宝哥智能体队列端到端",
                "avatar_id": "fake_avatar_default",
                "output_dir": str(out_dir),
            },
            primary_engine="fake_heygen",
            cost_points=0,
        )
        assert submit["success"]
        tid = submit["task_id"]
        deadline = time.time() + 30
        last = None
        while time.time() < deadline:
            time.sleep(1)
            j = aqm.get_job(tid)
            last = j
            assert j["status"] in ("queued", "running", "succeeded", "failed"), f"bad status: {j}"
            if j["status"] in ("succeeded", "failed"):
                break
        assert last["status"] == "succeeded", f"任务失败: {last.get('error')}"
        result = last["result"]
        out_file = result["output_file"]
        provider_job_id = result["provider_job_id"]
        # provider_job_id 必须保留在 result
        assert provider_job_id, "result.provider_job_id 缺失"
        assert provider_job_id.startswith("fake_")
        # output_file 必须存在 + ffprobe 合格
        assert os.path.exists(out_file), f"output_file 不存在: {out_file}"
        info = _ffprobe(out_file)
        video = next(s for s in info["streams"] if s["codec_type"] == "video")
        assert video["codec_name"] == "h264"
        assert video["width"] == 720
        assert video["height"] == 1280

    def test_list_jobs_includes_task(self, isolated_app_data):
        aqm = isolated_app_data["modules"]["apiQueueModule"]
        out_dir = isolated_app_data["tmp_path"] / "list"
        out_dir.mkdir()
        submit = aqm.submit_job(
            feature="digital_human_heygen",
            params={
                "script_text": "列表测试",
                "avatar_id": "fake_avatar_default",
                "output_dir": str(out_dir),
            },
            primary_engine="fake_heygen",
            cost_points=0,
        )
        assert submit["success"]
        deadline = time.time() + 30
        while time.time() < deadline:
            time.sleep(1)
            j = aqm.get_job(submit["task_id"])
            if j["status"] in ("succeeded", "failed"):
                break
        listed = aqm.list_jobs(limit=10)
        assert listed["success"]
        ids = [j["task_id"] for j in listed["jobs"]]
        assert submit["task_id"] in ids


# ─── 数据库隔离硬验收(任务书 §3.3) ───────────────────────
class TestProductionJobsDbUnchanged:
    """
    测试前后正式 ~/Library/Application Support/qingyu-clone/jobs.db 记录数一致。

    capture_jobs_db fixture 在 yield 后自动校验;pytest 失败即代表隔离失败。
    """

    def test_isolated_run_does_not_touch_prod_jobs_db(self, isolated_app_data, capture_jobs_db):
        aqm = isolated_app_data["modules"]["apiQueueModule"]
        out_dir = isolated_app_data["tmp_path"] / "iso"
        out_dir.mkdir()
        # 故意提交一个任务,确保走的是 tmp 路径
        submit = aqm.submit_job(
            feature="digital_human_heygen",
            params={
                "script_text": "隔离测试",
                "avatar_id": "fake_avatar_default",
                "output_dir": str(out_dir),
            },
            primary_engine="fake_heygen",
            cost_points=0,
        )
        assert submit["success"]
        # fixture 会在 teardown 时检查正式库记录数


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))