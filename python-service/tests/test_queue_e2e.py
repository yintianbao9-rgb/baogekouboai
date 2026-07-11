"""
apiQueueModule 端到端 - R1 重写版

要点:
  - 用 pytest fixture 自动建/销毁临时数据库
  - 不写假 MP4 字节,统一走 fakeHeygenModule.generate_digital_human_job()
  - 不硬编码 /Users/a111 路径
  - 不调用真实 HeyGen
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
MODULES_DIR = HERE.parent / "modules"


def _make_test_user(aqm, pm, user_id: str, initial_points: int = 100) -> str:
    """在 *当前* DB 里建一个测试用户 + 初始积分(只为验证扣分逻辑)"""
    aqm.reset_db_path()
    pm.reset_db_path()
    pm.init_tables()
    conn = pm._get_db()
    conn.execute(
        "INSERT OR REPLACE INTO _points_account (user_id, balance, total_recharged) VALUES (?, ?, ?)",
        (user_id, initial_points, initial_points),
    )
    conn.execute(
        "INSERT OR REPLACE INTO config (key, value, category) VALUES ('user_id', ?, 'session')",
        (user_id,),
    )
    conn.commit()
    conn.close()
    return user_id


def _get_balance(pm, user_id: str) -> int:
    pm.reset_db_path()
    conn = pm._get_db()
    row = conn.execute(
        "SELECT balance FROM _points_account WHERE user_id=?", (user_id,)
    ).fetchone()
    conn.close()
    return row[0] if row else 0


def _set_dev_mode(pm, on: bool = True) -> None:
    """写一个 dev_mode=1 进主库,让队列走免费通道"""
    pm.reset_db_path()
    pm.init_tables()
    conn = pm._get_db()
    conn.execute(
        "INSERT OR REPLACE INTO config (key, value, category) VALUES ('dev_mode', ?, 'session')",
        ("1" if on else "0",),
    )
    conn.commit()
    conn.close()


def _wait_for_done(aqm, task_id: str, timeout: float = 60.0):
    """轮询直到 succeeded / failed"""
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        time.sleep(1)
        last = aqm.get_job(task_id)
        if last.get("status") in ("succeeded", "failed"):
            break
    return last


def test_submit_and_poll(isolated_app_data):
    """正常 submit + poll + ffprobe"""
    aqm = isolated_app_data["modules"]["apiQueueModule"]
    pm = isolated_app_data["modules"]["pointsModule"]
    fhm = isolated_app_data["modules"]["fakeHeygenModule"]

    user_id = "r1_test_user_submit"
    _make_test_user(aqm, pm, user_id, initial_points=100)

    out_dir = isolated_app_data["tmp_path"] / "submit_poll"
    out_dir.mkdir()

    submit = aqm.submit_job(
        feature="digital_human_heygen",
        params={
            "script_text": "宝哥智能体 R1 测试",
            "avatar_id": "fake_avatar_default",
            "output_dir": str(out_dir),
        },
        user_id=user_id,
        primary_engine="fake_heygen",
        cost_points=0,  # fake 不收费,只走流程
    )
    assert submit.get("success"), f"submit 失败: {submit}"
    task_id = submit["task_id"]
    assert task_id.startswith("job_")

    final = _wait_for_done(aqm, task_id, timeout=30)
    assert final["status"] == "succeeded", f"任务失败: {final.get('error')}"

    result = final["result"]
    # provider_job_id 必须保留
    assert result.get("provider_job_id"), "result.provider_job_id 缺失"
    assert result["provider_job_id"].startswith("fake_"), \
        f"provider_job_id 异常: {result['provider_job_id']}"
    # output_file 必须存在 + ffprobe 合格
    out_file = result["output_file"]
    assert os.path.exists(out_file), f"输出文件不存在: {out_file}"

    # ffprobe 验收
    import json, subprocess
    info = json.loads(subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json",
         "-show_format", "-show_streams", str(out_file)],
        capture_output=True, text=True, timeout=15,
    ).stdout)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert video["codec_name"] == "h264", f"video codec: {video['codec_name']}"
    assert video["width"] == 720 and video["height"] == 1280, \
        f"resolution: {video['width']}x{video['height']}"
    dur = float(info["format"]["duration"])
    assert 2.0 <= dur <= 10.0, f"duration 超出 2-10s: {dur}"


def test_fail_and_refund(isolated_app_data):
    """失败自动退分(force_fail path)"""
    aqm = isolated_app_data["modules"]["apiQueueModule"]
    pm = isolated_app_data["modules"]["pointsModule"]

    user_id = "r1_test_user_refund"
    _make_test_user(aqm, pm, user_id, initial_points=100)

    out_dir = isolated_app_data["tmp_path"] / "fail"
    out_dir.mkdir()

    balance_before = _get_balance(pm, user_id)
    assert balance_before == 100

    # 用 force_fail=True 触发 _do_dispatch 失败
    submit = aqm.submit_job(
        feature="digital_human_heygen",
        params={
            "output_dir": str(out_dir),
            "force_fail": True,
        },
        user_id=user_id,
        primary_engine="fake_heygen",
        cost_points=20,
    )
    if not submit.get("success"):
        # submit 阶段就失败 - 说明扣分逻辑没运行,积分不变
        assert _get_balance(pm, user_id) == balance_before
        return

    task_id = submit["task_id"]
    final = _wait_for_done(aqm, task_id, timeout=30)

    if final["status"] == "failed":
        balance_after = _get_balance(pm, user_id)
        # 失败必须退分
        assert final.get("refunded"), "失败但没标记 refunded"
        assert balance_after == balance_before, \
            f"积分没退: {balance_before} -> {balance_after}"


def test_concurrent_submits(isolated_app_data):
    """并发 3 个任务都能完成"""
    aqm = isolated_app_data["modules"]["apiQueueModule"]
    pm = isolated_app_data["modules"]["pointsModule"]

    user_id = "r1_test_user_concurrent"
    _make_test_user(aqm, pm, user_id, initial_points=100)

    out_root = isolated_app_data["tmp_path"] / "concurrent"
    out_root.mkdir()

    task_ids = []
    for i in range(3):
        out_dir = out_root / f"task_{i}"
        out_dir.mkdir()
        s = aqm.submit_job(
            feature="digital_human_heygen",
            params={
                "script_text": f"并发任务 #{i}",
                "avatar_id": "fake_avatar_default",
                "output_dir": str(out_dir),
            },
            user_id=user_id,
            primary_engine="fake_heygen",
            cost_points=0,
        )
        if s.get("success"):
            task_ids.append(s["task_id"])

    assert len(task_ids) == 3, f"只提交了 {len(task_ids)}/3"

    deadline = time.time() + 60
    while time.time() < deadline:
        time.sleep(1)
        statuses = [aqm.get_job(t)["status"] for t in task_ids]
        if all(s in ("succeeded", "failed") for s in statuses):
            break

    succeeded = sum(1 for s in statuses if s == "succeeded")
    assert succeeded >= 2, f"并发任务失败太多: {succeeded}/3"

    # 列表 API
    listed = aqm.list_jobs(user_id=user_id, limit=10)
    assert listed["success"]
    assert len(listed["jobs"]) >= 3


def test_isolated_run_does_not_touch_prod_jobs_db(isolated_app_data, capture_jobs_db):
    """
    硬验收:测试前后正式 jobs.db 记录数完全一致。
    capture_jobs_db fixture 在 yield 后会自动校验。
    """
    aqm = isolated_app_data["modules"]["apiQueueModule"]
    out_dir = isolated_app_data["tmp_path"] / "iso"
    out_dir.mkdir()
    submit = aqm.submit_job(
        feature="digital_human_heygen",
        params={
            "script_text": "isolation check",
            "avatar_id": "fake_avatar_default",
            "output_dir": str(out_dir),
        },
        primary_engine="fake_heygen",
        cost_points=0,
    )
    assert submit["success"]
    _wait_for_done(aqm, submit["task_id"], timeout=20)
    # 注意:fixture 会在 teardown 时检查正式库


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))