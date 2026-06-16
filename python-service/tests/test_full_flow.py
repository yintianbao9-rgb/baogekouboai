"""
全流程真·端到端测试
模拟一个真实客户的完整旅程：注册→加积分→提交任务→看到视频→积分扣减

用法:
    cd /Users/a111/qingyu-clone/python-service
    source venv/bin/activate
    DASHSCOPE_API_KEY=sk-xxx python ../tests/test_full_flow.py
"""
import os
import sys
import time
import sqlite3
import subprocess
import json
from datetime import datetime

# 1. 先确认 Python 服务在跑
PY_SERVICE = "http://127.0.0.1:15888"
DB = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")
JOB_DB = os.path.expanduser("~/Library/Application Support/qingyu-clone/jobs.db")
TEST_USER = f"e2e_user_{int(time.time())}"


def step(name):
    print()
    print("─" * 60)
    print(f"⏱  {name}")
    print("─" * 60)


def get_balance(user_id: str) -> int:
    conn = sqlite3.connect(DB)
    row = conn.execute("SELECT balance FROM _points_account WHERE user_id=?", (user_id,)).fetchone()
    conn.close()
    return row[0] if row else 0


def assert_eq(actual, expected, msg=""):
    if actual == expected:
        print(f"  ✅ {msg}: {actual}")
    else:
        print(f"  ❌ {msg}: 期望 {expected}, 实际 {actual}")
        raise AssertionError(msg)


def call_python_module(module: str, func: str, params: dict = None) -> dict:
    """通过 HTTP /call 调 Python 模块（模拟前端 python.call）"""
    import urllib.request
    body = json.dumps({"moduleName": module, "functionName": func, "params": params or {}}).encode()
    req = urllib.request.Request(
        f"{PY_SERVICE}/call",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode())


def cleanup():
    """清测试数据"""
    conn = sqlite3.connect(DB)
    conn.execute("DELETE FROM _points_account WHERE user_id=?", (TEST_USER,))
    conn.execute("DELETE FROM _points_history WHERE user_id=?", (TEST_USER,))
    conn.execute("DELETE FROM config WHERE key='user_id' AND value=? AND category='session'", (TEST_USER,))
    conn.commit()
    conn.close()

    jconn = sqlite3.connect(JOB_DB)
    jconn.execute("DELETE FROM jobs WHERE user_id=?", (TEST_USER,))
    jconn.commit()
    jconn.close()
    print("\n🧹 测试数据已清")


def main():
    # === 准备 ===
    print("=" * 60)
    print(f"🚀 全流程测试 - 用户 {TEST_USER}")
    print("=" * 60)

    # 0. 健康检查
    step("0. 健康检查")
    import urllib.request
    try:
        with urllib.request.urlopen(f"{PY_SERVICE}/health", timeout=5) as r:
            health = json.loads(r.read().decode())
            print(f"  Python 服务: {health['status']}")
            print(f"  模块数: {len(health['modules'])}")
            assert "apiQueueModule" in health['modules']
            assert "paymentModule" in health['modules']
            assert "humanModule" in health['modules']
            assert "pointsModule" in health['modules']
            print(f"  ✅ 所有关键模块已加载")
    except Exception as e:
        print(f"  ❌ Python 服务连不上: {e}")
        print("  请先启动: cd /Users/a111/qingyu-clone/python-service && ./venv/bin/python server.py --port 15888")
        sys.exit(1)

    # 检查素材
    audio = "/Users/a111/Downloads/test_male-qn-qingse.mp3"
    image = "/Users/a111/SadTalker/examples/source_image/art_0.png"
    assert os.path.exists(audio), f"测试音频不存在: {audio}"
    assert os.path.exists(image), f"测试图片不存在: {image}"
    print(f"  ✅ 测试素材齐全")

    # === 场景 1：成功路径 ===
    print("\n" + "=" * 60)
    print("🟢 场景 1: 成功路径（aliyun480 跑通）")
    print("=" * 60)

    # 1. 模拟管理员给用户充值 200 积分
    step("1. 管理员给用户充值 200 积分")
    conn = sqlite3.connect(DB)
    conn.execute("INSERT INTO _points_account (user_id, balance, total_recharged) VALUES (?, 200, 200)", (TEST_USER,))
    conn.execute("INSERT OR REPLACE INTO config (key, value, category) VALUES ('user_id', ?, 'session')", (TEST_USER,))
    conn.commit()
    conn.close()
    assert_eq(get_balance(TEST_USER), 200, "初始积分")

    # 2. 用户提交数字人任务
    step("2. 用户提交数字人任务（aliyun480，30 积分）")
    submit = call_python_module("apiQueueModule", "submit_job", {
        "feature": "digital_human_aliyun480",
        "params": {
            "audio_file": audio,
            "image_or_video": image,
            "output_dir": "/tmp/qingyu_e2e_test",
        },
        "user_id": TEST_USER,
        "primary_engine": "aliyun480",
        "cost_points": 30,
    })
    if not submit.get("success"):
        print(f"  ❌ 提交失败: {submit}")
        cleanup()
        sys.exit(1)
    task_id = submit["task_id"]
    print(f"  任务ID: {task_id}")
    print(f"  引擎: {submit.get('engine')}")

    # 3. 立即检查余额（应该扣了 30）
    step("3. 提交后立即查余额（应扣 30）")
    assert_eq(get_balance(TEST_USER), 170, "扣分后余额")

    # 4. 轮询任务状态
    step("4. 轮询任务状态（每 5 秒）")
    final = None
    for i in range(40):  # 最多 200 秒
        time.sleep(5)
        job = call_python_module("apiQueueModule", "get_job", {"task_id": task_id})
        if not job.get("success"):
            continue
        status = job.get("status")
        progress = job.get("progress", 0)
        msg = job.get("progress_msg", "")
        engines = job.get("engines_tried", [])
        print(f"  [{i+1:02d}] status={status} progress={progress}% engines={engines} {msg[:30]}")
        if status in ("succeeded", "failed"):
            final = job
            break

    # 5. 验证成功
    step("5. 验证成功结果")
    assert_eq(final["status"], "succeeded", "任务状态")
    output_file = final.get("result", {}).get("output_file")
    assert output_file, "没拿到 output_file"
    assert os.path.exists(output_file), f"视频文件不存在: {output_file}"
    size_kb = os.path.getsize(output_file) / 1024
    print(f"  ✅ 视频已生成: {output_file} ({size_kb:.0f}KB)")

    # 6. 验证余额（成功不应退分）
    step("6. 验证最终余额（成功不应退分）")
    assert_eq(get_balance(TEST_USER), 170, "成功最终余额")

    # === 场景 2：失败路径 ===
    print("\n" + "=" * 60)
    print("🔴 场景 2: 失败路径（自动退分）")
    print("=" * 60)

    # 7. 给用户再加 100 积分（确保有足够积分测试失败场景）
    step("7. 给用户再充 100 积分")
    conn = sqlite3.connect(DB)
    conn.execute("UPDATE _points_account SET balance=balance+100, total_recharged=total_recharged+100 WHERE user_id=?", (TEST_USER,))
    conn.commit()
    conn.close()
    assert_eq(get_balance(TEST_USER), 270, "再次充值后余额")

    # 8. 提交一个会失败的任务（image 给不存在路径）
    # 先等几秒确保场景 1 的 semaphore 释放
    step("8. 等 3 秒释放 semaphore")
    time.sleep(3)

    step("9. 提交一个会失败的任务（audio 给不存在路径，确保 aliyun/vc/sadtalker 都失败）")
    submit = call_python_module("apiQueueModule", "submit_job", {
        "feature": "digital_human_aliyun480",
        "params": {
            "audio_file": "/nonexistent/bad_audio.wav",  # audio 不存在会让所有引擎都 fail
            "image_or_video": image,  # 图片给好路径
            "output_dir": "/tmp/qingyu_e2e_fail",
        },
        "user_id": TEST_USER,
        "primary_engine": "aliyun480",
        "cost_points": 30,
    })
    if not submit.get("success"):
        print(f"  submit 阶段就失败（积分没扣）: {submit.get('error')}")
        assert_eq(get_balance(TEST_USER), 270, "余额")
    else:
        fail_task_id = submit["task_id"]
        print(f"  任务提交: {fail_task_id}")
        assert_eq(get_balance(TEST_USER), 240, "提交后余额")

        # 等失败（aliyun → volcengine → sadtalker 全部试一遍，需要时间）
        for i in range(60):  # 最多 5 分钟
            time.sleep(5)
            job = call_python_module("apiQueueModule", "get_job", {"task_id": fail_task_id})
            if job.get("status") in ("succeeded", "failed"):
                print(f"  任务在第 {i+1} 次轮询 ({5*(i+1)}秒) 完成")
                break

        # 10. 验证退分
        step("10. 验证失败退分")
        job = call_python_module("apiQueueModule", "get_job", {"task_id": fail_task_id})
        assert_eq(job["status"], "failed", "失败任务状态")
        assert_eq(job.get("refunded"), True, "退分标志")
        assert_eq(get_balance(TEST_USER), 270, "失败退分后余额")

    # === 总结 ===
    print("\n" + "=" * 60)
    print("🎉 全部场景通过！")
    print("=" * 60)
    print("""
✅ 场景 1（成功）：管理员加积分 → 提交任务 → 轮询进度 → 视频生成 → 积分正确扣减
✅ 场景 2（失败）：提交 → 任务失败 → 积分自动退还

📌 这个流程就是客户实际使用的流程（除了管理员加积分换成支付商回调）
📌 等接了支付商，把 admin.py 加积分的步骤换成"回调自动入账"即可
""")

    cleanup()


if __name__ == "__main__":
    main()
