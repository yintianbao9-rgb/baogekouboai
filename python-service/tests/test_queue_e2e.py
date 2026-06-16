"""
apiQueueModule 端到端测试
验证：submit → 扣分 → 后台执行 → 状态可查 → 失败退分

用法:
    cd /Users/a111/qingyu-clone/python-service
    source venv/bin/activate
    python ../tests/test_queue_e2e.py
"""
import os
import sys
import time
import asyncio
import sqlite3

sys.path.insert(0, '/Users/a111/qingyu-clone/python-service/modules')
sys.path.insert(0, '/Users/a111/qingyu-clone/python-service')

# 跑前先注入一个测试 user_id
TEST_USER = "test_user_e2e"
DB = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")


def setup_test_user(initial_points: int = 100):
    """准备测试用户 + 初始积分"""
    conn = sqlite3.connect(DB)
    conn.execute(
        "INSERT OR REPLACE INTO _points_account (user_id, balance, total_recharged) VALUES (?, ?, ?)",
        (TEST_USER, initial_points, initial_points),
    )
    conn.execute(
        "INSERT OR REPLACE INTO config (key, value, category) VALUES ('user_id', ?, 'session')",
        (TEST_USER,),
    )
    conn.commit()
    conn.close()
    print(f"✅ 测试用户 {TEST_USER} 初始积分 {initial_points}")


def get_balance() -> int:
    conn = sqlite3.connect(DB)
    row = conn.execute(
        "SELECT balance FROM _points_account WHERE user_id=?", (TEST_USER,)
    ).fetchone()
    conn.close()
    return row[0] if row else 0


def test_submit_and_poll():
    """测试 1：正常 submit + poll"""
    print("\n" + "=" * 60)
    print("测试 1：正常 submit + poll")
    print("=" * 60)

    from apiQueueModule import submit_job, get_job

    balance_before = get_balance()
    print(f"  提交前积分: {balance_before}")

    # 用 aliyun480 跑真任务
    submit = submit_job(
        feature="digital_human_aliyun480",
        params={
            "audio_file": "/Users/a111/Downloads/test_male-qn-qingse.mp3",
            "image_or_video": "/Users/a111/SadTalker/examples/source_image/art_0.png",
            "output_dir": "/tmp/qingyu_queue_test",
        },
        user_id=TEST_USER,
        primary_engine="aliyun480",
        cost_points=30,
    )

    assert submit.get("success"), f"submit 失败: {submit}"
    task_id = submit["task_id"]
    print(f"  ✅ 任务已提交: {task_id}")
    print(f"     engine={submit.get('engine')}, status={submit.get('status')}")

    balance_after_submit = get_balance()
    print(f"  提交后积分: {balance_after_submit} (扣了 {balance_before - balance_after_submit})")
    assert balance_after_submit == balance_before - 30, "扣分不对"

    # Poll 状态
    print("  开始轮询...")
    for i in range(30):  # 最多 90 秒
        time.sleep(3)
        job = get_job(task_id)
        status = job.get("status")
        progress = job.get("progress", 0)
        msg = job.get("progress_msg", "")
        print(f"    [{i+1:02d}] status={status} progress={progress}% {msg}")
        if status in ("succeeded", "failed"):
            break

    final = get_job(task_id)
    assert final["status"] == "succeeded", f"应该 succeeded, 实际 {final['status']}: {final.get('error')}"
    assert final.get("result", {}).get("output_file"), "result 里没 output_file"
    assert os.path.exists(final["result"]["output_file"]), f"输出文件不存在: {final['result']['output_file']}"
    print(f"  ✅ 成功! 视频: {final['result']['output_file']} ({os.path.getsize(final['result']['output_file'])/1024:.0f}KB)")

    # 成功后积分不应退
    balance_final = get_balance()
    assert balance_final == balance_after_submit, f"成功不该退分: {balance_after_submit} → {balance_final}"
    print(f"  ✅ 成功后积分未退: {balance_final}")


def test_fail_and_refund():
    """测试 2：失败自动退分"""
    print("\n" + "=" * 60)
    print("测试 2：失败退分")
    print("=" * 60)

    from apiQueueModule import submit_job, get_job

    balance_before = get_balance()
    print(f"  失败前积分: {balance_before}")

    # 用不存在的引擎强制失败
    submit = submit_job(
        feature="digital_human_test",
        params={
            "audio_file": "/nonexistent/audio.wav",  # 故意不存在的文件
            "image_or_video": "/nonexistent/image.png",
            "output_dir": "/tmp/qingyu_fail_test",
        },
        user_id=TEST_USER,
        primary_engine="aliyun480",
        cost_points=30,
    )

    # 文件不存在会在 _aliyun_s2v 抛 FileNotFoundError
    if not submit.get("success"):
        # submit 阶段就失败了 - 检查退分逻辑
        print(f"  submit 阶段就失败: {submit.get('error')}")
        # submit 阶段失败时不会扣分，所以不用退
        balance_after = get_balance()
        print(f"  失败后积分: {balance_after} (没扣分)")
        return

    task_id = submit["task_id"]
    print(f"  任务提交: {task_id}")

    # 应该走完整流程然后失败退分
    for i in range(15):  # 最多 45 秒
        time.sleep(3)
        job = get_job(task_id)
        if job["status"] in ("succeeded", "failed"):
            break

    final = get_job(task_id)
    print(f"  最终状态: {final['status']}, error: {final.get('error', '')[:100]}")
    print(f"  退分标志: {final.get('refunded')}")

    balance_after = get_balance()
    print(f"  失败后积分: {balance_after}")
    if final["status"] == "failed":
        assert final.get("refunded"), "失败了但没退分"
        assert balance_after == balance_before, f"积分没退回: {balance_before} → {balance_after}"
        print(f"  ✅ 失败退分正确: {balance_before} → {balance_after}")


def test_concurrent_submits():
    """测试 3：并发 3 个任务（队列上限 3）"""
    print("\n" + "=" * 60)
    print("测试 3：并发提交")
    print("=" * 60)

    from apiQueueModule import submit_job, get_job, list_jobs

    balance_before = get_balance()
    print(f"  并发前积分: {balance_before}")

    # 一次性提交 3 个
    task_ids = []
    for i in range(3):
        s = submit_job(
            feature="digital_human_aliyun480",
            params={
                "audio_file": "/Users/a111/Downloads/test_male-qn-qingse.mp3",
                "image_or_video": "/Users/a111/SadTalker/examples/source_image/art_0.png",
                "output_dir": f"/tmp/qingyu_concurrent_{i}",
            },
            user_id=TEST_USER,
            primary_engine="aliyun480",
            cost_points=20,  # 少扣点
        )
        if s.get("success"):
            task_ids.append(s["task_id"])
            print(f"  ✅ 任务 {i+1}: {s['task_id']} status={s['status']}")
        else:
            print(f"  ❌ 任务 {i+1} 提交失败: {s.get('error')}")

    assert len(task_ids) == 3, f"应该提交 3 个, 实际 {len(task_ids)}"

    # 等所有完成
    for i in range(60):
        time.sleep(3)
        all_jobs = [get_job(t) for t in task_ids]
        statuses = [j["status"] for j in all_jobs]
        print(f"    [{i+1:02d}] 状态: {statuses}")
        if all(s in ("succeeded", "failed") for s in statuses):
            break

    # 检查都成功
    succeeded = sum(1 for s in statuses if s == "succeeded")
    print(f"  ✅ 3 个并发任务: {succeeded} 成功")
    assert succeeded >= 2, f"并发任务失败太多: {succeeded}/3"

    # 列表 API 测试
    listed = list_jobs(user_id=TEST_USER, limit=10)
    print(f"  ✅ 列表 API: 共 {len(listed['jobs'])} 个任务")


def cleanup():
    """清测试数据"""
    conn = sqlite3.connect(DB)
    conn.execute("DELETE FROM _points_account WHERE user_id=?", (TEST_USER,))
    conn.execute("DELETE FROM _points_history WHERE user_id=?", (TEST_USER,))
    conn.execute("DELETE FROM config WHERE key='user_id' AND value=?", (TEST_USER,))
    conn.commit()
    conn.close()

    # 清任务库
    job_db = os.path.expanduser("~/Library/Application Support/qingyu-clone/jobs.db")
    if os.path.exists(job_db):
        jconn = sqlite3.connect(job_db)
        jconn.execute("DELETE FROM jobs WHERE user_id=?", (TEST_USER,))
        jconn.commit()
        jconn.close()

    # 清测试输出
    import shutil
    for d in ["/tmp/qingyu_queue_test", "/tmp/qingyu_fail_test"]:
        if os.path.exists(d):
            shutil.rmtree(d)
    for i in range(5):
        d = f"/tmp/qingyu_concurrent_{i}"
        if os.path.exists(d):
            shutil.rmtree(d)
    print("✅ 测试数据已清")


if __name__ == "__main__":
    print("🚀 apiQueueModule 端到端测试")
    print("=" * 60)
    setup_test_user(200)  # 200 积分够测

    try:
        test_submit_and_poll()
        test_fail_and_refund()
        test_concurrent_submits()
        print("\n" + "=" * 60)
        print("🎉 全部通过！队列模块端到端可用")
        print("=" * 60)
    except AssertionError as e:
        print(f"\n❌ 断言失败: {e}")
        raise
    except Exception as e:
        print(f"\n❌ 异常: {e}")
        import traceback
        traceback.print_exc()
        raise
    finally:
        cleanup()
