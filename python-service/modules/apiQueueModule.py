"""
API 任务队列 - 多 API 并发调度 / 失败自动 failover / 进度可查

设计目标：
  1. 提交即返回 task_id，前端不阻塞
  2. 失败自动切下一个 engine（aliyun → volcengine → sadtalker 兜底）
  3. 进度可查（前端轮询）
  4. 用纯线程（不用 asyncio），避免跨 event loop 的坑

任务存到 ~/Library/Application Support/qingyu-clone/jobs.db
（与主业务 qingyu.db 隔离，删除/重置不影响积分数据）
"""
import os
import time
import json
import uuid
import sqlite3
import threading
import logging
import traceback
import importlib
from datetime import datetime

logger = logging.getLogger("apiQueueModule")

JOB_DB = os.path.expanduser(
    "~/Library/Application Support/qingyu-clone/jobs.db"
)


def _db():
    conn = sqlite3.connect(JOB_DB)
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def _is_dev_mode() -> bool:
    """开发模式：跳过积分扣减和余额检查（自己测试用）"""
    main_db = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")
    try:
        conn = sqlite3.connect(main_db)
        conn.execute("PRAGMA busy_timeout = 3000")
        row = conn.execute("SELECT value FROM config WHERE key='dev_mode'").fetchone()
        conn.close()
        return bool(row and row[0] == "1")
    except Exception:
        return False


def get_status() -> dict:
    """队列状态：dev_mode 状态、并发数、任务数"""
    conn = _db()
    try:
        dev = _is_dev_mode()
        total = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        queued = conn.execute("SELECT COUNT(*) FROM jobs WHERE status='queued'").fetchone()[0]
        running = conn.execute("SELECT COUNT(*) FROM jobs WHERE status='running'").fetchone()[0]
        succeeded = conn.execute("SELECT COUNT(*) FROM jobs WHERE status='succeeded'").fetchone()[0]
        failed = conn.execute("SELECT COUNT(*) FROM jobs WHERE status='failed'").fetchone()[0]
        return {
            "success": True,
            "dev_mode": dev,
            "total_jobs": total,
            "queued": queued,
            "running": running,
            "succeeded": succeeded,
            "failed": failed,
        }
    finally:
        conn.close()


def _init():
    conn = _db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY,
            user_id TEXT,
            feature TEXT NOT NULL,
            status TEXT NOT NULL,            -- queued/running/succeeded/failed
            engine TEXT,                     -- aliyun720/aliyun480/volcengine_dh/...
            engines_tried TEXT,              -- JSON list
            params TEXT,                     -- JSON
            result TEXT,                     -- JSON
            error TEXT,
            progress INTEGER DEFAULT 0,      -- 0-100
            progress_msg TEXT,
            cost_points INTEGER DEFAULT 0,
            refunded INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now')),
            finished_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
        CREATE INDEX IF NOT EXISTS idx_jobs_user ON jobs(user_id);
    """)
    conn.commit()
    conn.close()


_init()

# 单进程内任务队列
# 纯线程实现：用 threading.Semaphore 限流（不用 asyncio，避免跨 event loop 坑）
_thread_sem: threading.Semaphore = None
_thread_lock = threading.Lock()


def _ensure_semaphore() -> threading.Semaphore:
    """并发上限：同时跑 3 个任务（视频生成是上传下载密集）"""
    global _thread_sem
    if _thread_sem is None:
        with _thread_lock:
            if _thread_sem is None:
                _thread_sem = threading.Semaphore(3)
    return _thread_sem


# ─── 引擎调度策略 ─────────────────────────────────
# 数字人 dispatch 顺序：先 aliyun（最稳），失败再 volcengine，再 sadtalker
ENGINE_CHAIN = {
    "digital_human": ["aliyun720", "aliyun480", "volcengine_dh", "sadtalker"],
    "default": ["primary"],
}


def _resolve_feature(feature: str) -> str:
    """把 digital_human_aliyun480 这种带后缀的 feature 还原成 digital_human"""
    if feature.startswith("digital_human"):
        return "digital_human"
    return feature


def _next_engine(current: str, feature: str) -> str | None:
    feature_key = _resolve_feature(feature)
    chain = ENGINE_CHAIN.get(feature_key, ENGINE_CHAIN["default"])
    if current not in chain:
        return chain[0]
    idx = chain.index(current)
    if idx + 1 < len(chain):
        return chain[idx + 1]
    return None


# ─── 公开 API ─────────────────────────────────
def submit_job(
    feature: str,
    params: dict,
    user_id: str = None,
    primary_engine: str = None,
    cost_points: int = 0,
) -> dict:
    """
    提交任务，立即返回 task_id
    后台 asyncio 协程真正执行
    """
    # 开发者模式：跳过扣分（self-test 用）
    if _is_dev_mode():
        cost_points = 0

    # 扣分（如需）
    if cost_points > 0:
        try:
            from pointsModule import deduct_points
            deduct_result = deduct_points(
                user_id=user_id,
                feature=feature,
                description=f"任务预扣 {cost_points} 积分",
                points=cost_points,
            )
            if not deduct_result.get("success"):
                return {
                    "success": False,
                    "error": deduct_result.get("error", "积分扣减失败"),
                }
        except Exception as e:
            logger.error(f"[queue] 扣分异常: {e}")
            return {"success": False, "error": f"扣分失败: {e}"}

    job_id = f"job_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
    engine = primary_engine or ENGINE_CHAIN.get(feature, ["primary"])[0]

    conn = _db()
    conn.execute(
        """INSERT INTO jobs
           (id, user_id, feature, status, engine, engines_tried, params, cost_points, progress)
           VALUES (?, ?, ?, 'queued', ?, ?, ?, ?, 0)""",
        (job_id, user_id, feature, engine, json.dumps([engine]), json.dumps(params), cost_points),
    )
    conn.commit()
    conn.close()

    # 启动后台任务（纯线程，不用 asyncio）
    def _runner():
        try:
            _run_job_sync(job_id, feature, engine, params, user_id, cost_points)
        except Exception as e:
            logger.error(f"[queue] runner 异常: {e}")
            logger.error(traceback.format_exc())
            try:
                _update_job(
                    job_id,
                    status="failed",
                    error=f"runner error: {type(e).__name__}: {e}",
                    finished_at=datetime.utcnow().isoformat(),
                )
                if cost_points > 0 and user_id:
                    _refund_points(user_id, cost_points, job_id)
            except Exception as e2:
                logger.error(f"[queue] 清理任务失败: {e2}")

    threading.Thread(target=_runner, daemon=True).start()

    return {
        "success": True,
        "task_id": job_id,
        "status": "queued",
        "engine": engine,
    }


def _run_job_sync(job_id: str, feature: str, engine: str, params: dict, user_id: str, cost_points: int):
    """同步版任务执行（在线程里跑）"""
    sem = _ensure_semaphore()
    sem.acquire()
    try:
        _run_job_inner(job_id, feature, engine, params, user_id, cost_points)
    finally:
        sem.release()


def _run_job_inner(job_id: str, feature: str, engine: str, params: dict, user_id: str, cost_points: int):
    """实际跑任务，引擎失败时自动 failover"""
    _update_job(job_id, status="running", progress=5, progress_msg="排队完成，开始执行")

    engines_tried = [engine]
    current = engine

    while current:
        try:
            _update_job(
                job_id, engine=current, progress=10,
                progress_msg=f"使用 {current} 生成中...",
            )
            logger.info(f"[queue] {job_id} 启动 engine={current}")

            result = _do_dispatch(feature, current, params)

            _update_job(
                job_id,
                status="succeeded",
                progress=100,
                progress_msg="完成",
                result=json.dumps(result, ensure_ascii=False),
                engines_tried=json.dumps(engines_tried),
                finished_at=datetime.utcnow().isoformat(),
            )
            logger.info(f"[queue] {job_id} 成功 (engine={current})")
            return

        except Exception as e:
            err = f"{type(e).__name__}: {e}"
            logger.warning(f"[queue] {job_id} engine={current} 失败: {err}")
            logger.debug(traceback.format_exc())
            next_engine = _next_engine(current, feature)
            if next_engine:
                engines_tried.append(next_engine)
                current = next_engine
                _update_job(
                    job_id, engine=current, progress=20,
                    progress_msg=f"{engines_tried[-2]} 失败，切换到 {next_engine}",
                    engines_tried=json.dumps(engines_tried),
                )
            else:
                _update_job(
                    job_id,
                    status="failed",
                    error=err,
                    engines_tried=json.dumps(engines_tried),
                    finished_at=datetime.utcnow().isoformat(),
                )
                logger.error(f"[queue] {job_id} 所有引擎都失败: {err}")
                if cost_points > 0 and user_id:
                    _refund_points(user_id, cost_points, job_id)
                return


def get_job(task_id: str) -> dict:
    """查询任务状态"""
    conn = _db()
    row = conn.execute(
        """SELECT id, user_id, feature, status, engine, engines_tried,
                  progress, progress_msg, result, error, cost_points, refunded,
                  created_at, updated_at, finished_at
           FROM jobs WHERE id=?""",
        (task_id,),
    ).fetchone()
    conn.close()
    if not row:
        return {"success": False, "error": "task not found"}
    return {
        "success": True,
        "task_id": row[0],
        "user_id": row[1],
        "feature": row[2],
        "status": row[3],
        "engine": row[4],
        "engines_tried": json.loads(row[5] or "[]"),
        "progress": row[6],
        "progress_msg": row[7],
        "result": json.loads(row[8]) if row[8] else None,
        "error": row[9],
        "cost_points": row[10],
        "refunded": bool(row[11]),
        "created_at": row[12],
        "updated_at": row[13],
        "finished_at": row[14],
    }


def list_jobs(user_id: str = None, limit: int = 20) -> dict:
    """列出任务（用户/管理用）"""
    conn = _db()
    if user_id:
        rows = conn.execute(
            """SELECT id, feature, status, engine, progress, created_at, finished_at,
                      engines_tried, result, error, cost_points, refunded
               FROM jobs WHERE user_id=? ORDER BY created_at DESC LIMIT ?""",
            (user_id, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            """SELECT id, feature, status, engine, progress, created_at, finished_at,
                      engines_tried, result, error, cost_points, refunded
               FROM jobs ORDER BY created_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()
    conn.close()
    return {
        "success": True,
        "jobs": [
            {
                "task_id": r[0], "feature": r[1], "status": r[2],
                "engine": r[3], "progress": r[4],
                "engines_tried": json.loads(r[7] or "[]"),
                "result": json.loads(r[8]) if r[8] else None,
                "error": r[9],
                "cost_points": r[10],
                "refunded": bool(r[11]),
                "created_at": r[5], "finished_at": r[6],
            }
            for r in rows
        ],
    }


# ─── 内部 dispatcher ─────────────────────────────────
def _do_dispatch(feature: str, engine: str, params: dict) -> dict:
    """同步执行具体任务"""
    feature_key = _resolve_feature(feature)
    if feature_key == "digital_human":
        hm = importlib.import_module("humanModule")
        return hm.generateDigitalHuman(
            audio_file=params.get("audio_file"),
            video_file=params.get("image_or_video"),
            output_dir=params.get("output_dir"),
            model_version=engine,
        )
    raise NotImplementedError(f"feature {feature} 未实现")


def _update_job(job_id, **fields):
    if not fields:
        return
    fields["updated_at"] = datetime.utcnow().isoformat()
    set_clause = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [job_id]
    conn = _db()
    conn.execute(f"UPDATE jobs SET {set_clause} WHERE id=?", vals)
    conn.commit()
    conn.close()


def _refund_points(user_id: str, points: int, job_id: str):
    """任务失败时退还积分"""
    try:
        from pointsModule import add_bonus_points
        add_bonus_points(
            user_id=user_id,
            points=points,
            reason=f"任务 {job_id} 失败自动退款",
        )
        conn = _db()
        conn.execute("UPDATE jobs SET refunded=1 WHERE id=?", (job_id,))
        conn.commit()
        conn.close()
        logger.info(f"[queue] {job_id} 退还 {points} 积分给 {user_id}")
    except Exception as e:
        logger.error(f"[queue] 退款失败: {e}")
