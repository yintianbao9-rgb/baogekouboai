"""
积分系统 - 充值 · 扣点 · 消费记录

积分规则：
  - 1元 = 10积分
  - 积分永久有效（无过期）
  - 每个功能单独定价，扣点透明

功能扣点表：
  ┌──────────────────────────┬──────────┬──────────────┐
  │ 功能                      │ 扣点      │ 单价估算     │
  ├──────────────────────────┼──────────┼──────────────┤
  │ 文案提取（抖音链接解析）    │ 2        │ ~0.2元       │
  │ ASR 语音识别（本地）       │ 5        │ ~0.5元       │
  │ 文案改写（LLM调用）       │ 3        │ ~0.3元       │
  │ 标题生成                  │ 1        │ ~0.1元       │
  │ 法务审查                  │ 2        │ ~0.2元       │
  │ TTS 语音合成              │ 4/次     │ ~0.4元       │
  │ 数字人 - 阿里云万相 480P  │ 30/次    │ ~3元         │
  │ 数字人 - 阿里云万相 720P  │ 60/次    │ ~6元         │
  │ 数字人 - SadTalker（本地） │ 0（免费） │ 0元          │
  │ 数字人 - InfiniteTalk     │ 20/次    │ ~2元         │
  │ 视频合成（BGM+字幕）       │ 10/次    │ ~1元         │
  │ 封面生成                  │ 3/次     │ ~0.3元       │
  │ 声音克隆（MiniMax）       │ 15/次    │ ~1.5元       │
  │ 视频发布（多平台）         │ 1/次     │ ~0.1元       │
  └──────────────────────────┴──────────┴──────────────┘

充值套餐：
  ┌────────────────┬──────────┬──────────┐
  │ 套餐名          │ 积分数量   │ 价格      │
  ├────────────────┼──────────┼──────────┤
  │ 小试牛刀        │ 100      │ ¥10      │
  │ 初露锋芒        │ 600      │ ¥50（送20）│
  │ 大展拳脚        │ 1500     │ ¥100（送100）│
  │ 驾轻就熟        │ 4000     │ ¥250（送250）│
  │ 得心应手        │ 10000    │ ¥500（送500）│
  └────────────────┴──────────┴──────────┘
"""
import os
import sqlite3
import time
import logging
import json
from datetime import datetime

logger = logging.getLogger("pointsModule")

_DEFAULT_APP_DATA = os.path.expanduser(
    "~/Library/Application Support/qingyu-clone"
)
APP_DATA_DIR = os.environ.get("QINGYU_APP_DATA_DIR", _DEFAULT_APP_DATA)
DB_PATH = os.environ.get(
    "QINGYU_MAIN_DB",
    os.path.join(APP_DATA_DIR, "qingyu.db"),
)


def _get_db():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA busy_timeout = 3000")
    return conn


# 测试可调用：清掉路径缓存，重新读环境变量
def reset_db_path():
    global DB_PATH, APP_DATA_DIR
    APP_DATA_DIR = os.environ.get("QINGYU_APP_DATA_DIR", _DEFAULT_APP_DATA)
    DB_PATH = os.environ.get(
        "QINGYU_MAIN_DB",
        os.path.join(APP_DATA_DIR, "qingyu.db"),
    )


def _get_user_id_from_token(token: str = "") -> str:
    """从 token 解析 user_id（复用 userModule 的验证逻辑）"""
    if not token:
        # 从 config 读取当前 token
        conn = _get_db()
        row = conn.execute(
            "SELECT value FROM config WHERE key='user_id'"
        ).fetchone()
        conn.close()
        return row[0] if row else None
    try:
        import base64, hashlib, secrets
        raw = base64.urlsafe_b64decode(token.encode()).decode()
        user_id = raw.split(":")[0]
        return user_id
    except Exception:
        return None


def init_tables():
    """初始化积分相关表"""
    conn = _get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS config (
            key TEXT PRIMARY KEY,
            value TEXT,
            category TEXT
        );

        CREATE TABLE IF NOT EXISTS _points_account (
            user_id TEXT PRIMARY KEY,
            balance INTEGER DEFAULT 0,
            total_recharged INTEGER DEFAULT 0,
            total_consumed INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS _points_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            type TEXT NOT NULL,          -- recharge / consume / refund / bonus
            points INTEGER NOT NULL,     -- 正数=增加，负数=消费
            balance_before INTEGER,
            balance_after INTEGER,
            feature TEXT,               -- 如 'digital_human', 'tts', 'asr' 等
            description TEXT,
            order_id TEXT,              -- 充值订单号
            created_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS _recharge_package (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            points INTEGER NOT NULL,
            price INTEGER NOT NULL,      -- 价格（分），100 = ¥1
            bonus_points INTEGER DEFAULT 0,
            is_active INTEGER DEFAULT 1,
            sort_order INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now'))
        );
    """)

    # 插入默认充值套餐
    default_packages = [
        ("pkg_trial", "小试牛刀", 100, 100, 0, 1),
        ("pkg_basic", "初露锋芒", 600, 500, 20, 2),
        ("pkg_standard", "大展拳脚", 1500, 1000, 100, 3),
        ("pkg_pro", "驾轻就熟", 4000, 2500, 250, 4),
        ("pkg_enterprise", "得心应手", 10000, 5000, 500, 5),
    ]
    for pkg in default_packages:
        conn.execute("""
            INSERT OR IGNORE INTO _recharge_package
            (id, name, points, price, bonus_points, sort_order)
            VALUES (?, ?, ?, ?, ?, ?)
        """, pkg)

    conn.commit()
    conn.close()
    logger.info("[points] Tables initialized")


# ─── 功能扣点配置 ─────────────────────────────────
POINTS_COST = {
    "video_parse": {"points": 2, "name": "视频解析", "unit": "次"},
    "asr": {"points": 5, "name": "语音识别", "unit": "次"},
    "llm_rewrite": {"points": 3, "name": "文案改写", "unit": "次"},
    "llm_title": {"points": 1, "name": "标题生成", "unit": "次"},
    "llm_legal": {"points": 2, "name": "法务审查", "unit": "次"},
    "tts": {"points": 4, "name": "语音合成", "unit": "次"},
    "digital_human_sadtalker": {"points": 0, "name": "数字人(SadTalker)", "unit": "次"},
    "digital_human_aliyun480": {"points": 30, "name": "数字人(阿里云480P)", "unit": "次"},
    "digital_human_aliyun720": {"points": 60, "name": "数字人(阿里云720P)", "unit": "次"},
    "digital_human_volcengine": {"points": 50, "name": "数字人(火山引擎)", "unit": "次"},
    "digital_human_infinitetalk": {"points": 20, "name": "数字人(InfiniteTalk)", "unit": "次"},
    "video_compose": {"points": 10, "name": "视频合成", "unit": "次"},
    "cover_generate": {"points": 3, "name": "封面生成", "unit": "次"},
    "voice_clone": {"points": 15, "name": "声音克隆", "unit": "次"},
    "publish": {"points": 1, "name": "视频发布", "unit": "次"},
}


def get_cost_config() -> dict:
    """返回所有功能的扣点配置"""
    return POINTS_COST


def get_balance(user_id: str = "") -> dict:
    """查询积分余额"""
    uid = user_id or _get_user_id_from_token("")
    if not uid:
        return {"success": False, "error": "未登录"}

    conn = _get_db()
    try:
        row = conn.execute(
            "SELECT balance, total_recharged, total_consumed FROM _points_account WHERE user_id=?",
            (uid,),
        ).fetchone()
        if not row:
            # 自动创建账户
            conn.execute(
                "INSERT INTO _points_account (user_id, balance) VALUES (?, 0)",
                (uid,)
            )
            conn.commit()
            row = (0, 0, 0)
        return {
            "success": True,
            "balance": row[0],
            "total_recharged": row[1],
            "total_consumed": row[2],
        }
    finally:
        conn.close()


def deduct_points(
    user_id: str = "",
    feature: str = "",
    description: str = "",
    points: int = None,
) -> dict:
    """
    扣减积分（原子操作，先查后扣）

    参数:
        feature: 功能标识，对应 POINTS_COST 的 key
        points: 手动指定扣点数（如果 feature 不在配置表里）
    """
    uid = user_id or _get_user_id_from_token("")
    if not uid:
        return {"success": False, "error": "未登录"}

    cost = points if points is not None else (POINTS_COST.get(feature, {}).get("points", 0))
    if cost == 0:
        # 免费功能，直接通过
        return {"success": True, "points": 0, "balance": None, "feature": feature}

    if cost < 0:
        return {"success": False, "error": "扣点数不能为负"}

    conn = _get_db()
    try:
        # 原子扣减：先查余额再更新
        row = conn.execute(
            "SELECT balance FROM _points_account WHERE user_id=?",
            (uid,),
        ).fetchone()
        if not row:
            conn.execute(
                "INSERT INTO _points_account (user_id, balance) VALUES (?, 0)",
                (uid,)
            )
            conn.commit()
            current_balance = 0
        else:
            current_balance = row[0]

        if current_balance < cost:
            return {
                "success": False,
                "error": f"积分不足，当前余额 {current_balance}，需要 {cost}",
                "balance": current_balance,
                "required": cost,
            }

        new_balance = current_balance - cost
        conn.execute(
            "UPDATE _points_account SET balance=?, total_consumed=total_consumed+?, updated_at=datetime('now') WHERE user_id=?",
            (new_balance, cost, uid)
        )
        conn.execute(
            """INSERT INTO _points_history
               (user_id, type, points, balance_before, balance_after, feature, description)
               VALUES (?, 'consume', ?, ?, ?, ?, ?)""",
            (uid, -cost, current_balance, new_balance, feature, description)
        )
        conn.commit()

        logger.info(f"[points] Deduct {cost} for {feature} by {uid}, balance {current_balance} → {new_balance}")
        return {
            "success": True,
            "points": -cost,
            "balance_before": current_balance,
            "balance_after": new_balance,
            "feature": feature,
            "cost": cost,
        }
    finally:
        conn.close()


def recharge(order_id: str, package_id: str, user_id: str = "", actual_price: int = None) -> dict:
    """
    积分充值（模拟支付回调）

    参数:
        order_id: 外部订单号（如支付宝/微信支付单号）
        package_id: 套餐 ID
        actual_price: 实际支付金额（分），用于校验
    """
    uid = user_id or _get_user_id_from_token("")
    if not uid:
        return {"success": False, "error": "未登录"}

    conn = _get_db()
    try:
        # 检查订单是否已处理（幂等性）
        existing = conn.execute(
            "SELECT id FROM _points_history WHERE order_id=? AND type='recharge'",
            (order_id,)
        ).fetchone()
        if existing:
            return {"success": False, "error": "订单已处理，请勿重复提交"}

        # 查询套餐
        pkg = conn.execute(
            "SELECT name, points, price, bonus_points FROM _recharge_package WHERE id=? AND is_active=1",
            (package_id,)
        ).fetchone()
        if not pkg:
            return {"success": False, "error": f"套餐不存在: {package_id}"}

        name, base_points, price, bonus = pkg
        total_points = base_points + bonus

        # 价格校验（防止低价注入）
        if actual_price is not None and actual_price < price:
            return {"success": False, "error": f"支付金额不足：需 {price}分，实付 {actual_price}分"}

        # 入账
        conn.execute("""
            INSERT INTO _points_account (user_id, balance, total_recharged)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                balance = balance + ?,
                total_recharged = total_recharged + ?
        """, (uid, total_points, total_points, total_points, total_points))

        conn.execute(
            """INSERT INTO _points_history
               (user_id, type, points, balance_before, balance_after, feature, description, order_id)
               VALUES (?, 'recharge', ?, 0, ?, 'recharge', ?, ?)""",
            (uid, total_points, total_points, f"{name}（含赠送{bonus}积分）", order_id)
        )
        conn.commit()

        new_row = conn.execute(
            "SELECT balance FROM _points_account WHERE user_id=?", (uid,)
        ).fetchone()

        logger.info(f"[points] Recharged {total_points} to {uid}: {name}")
        return {
            "success": True,
            "package_name": name,
            "base_points": base_points,
            "bonus_points": bonus,
            "total_points": total_points,
            "balance": new_row[0] if new_row else total_points,
        }
    finally:
        conn.close()


def refund_points(order_id: str, user_id: str = "") -> dict:
    """
    退款（退款时加回积分）
    """
    uid = user_id or _get_user_id_from_token("")
    if not uid:
        return {"success": False, "error": "未登录"}

    conn = _get_db()
    try:
        # 查询原订单
        row = conn.execute(
            """SELECT points, balance_before FROM _points_history
               WHERE order_id=? AND type='recharge' AND user_id=?""",
            (order_id, uid)
        ).fetchone()
        if not row:
            return {"success": False, "error": "订单不存在或无权退款"}

        refund_pts = abs(row[0])
        old_balance = row[1]
        new_balance = old_balance + refund_pts

        conn.execute(
            "UPDATE _points_account SET balance=balance+?, total_recharged=total_recharged-? WHERE user_id=?",
            (refund_pts, refund_pts, uid)
        )
        conn.execute(
            """INSERT INTO _points_history
               (user_id, type, points, balance_before, balance_after, feature, description, order_id)
               VALUES (?, 'refund', ?, ?, ?, 'recharge', '退款', ?)""",
            (uid, refund_pts, old_balance, new_balance, order_id)
        )
        conn.commit()
        logger.info(f"[points] Refunded {refund_pts} to {uid}")
        return {"success": True, "refund_points": refund_pts, "balance": new_balance}
    finally:
        conn.close()


def get_history(user_id: str = "", limit: int = 50, offset: int = 0) -> dict:
    """消费记录"""
    uid = user_id or _get_user_id_from_token("")
    if not uid:
        return {"success": False, "error": "未登录"}

    conn = _get_db()
    try:
        rows = conn.execute(
            """SELECT id, type, points, balance_before, balance_after,
                      feature, description, order_id, created_at
               FROM _points_history
               WHERE user_id=?
               ORDER BY created_at DESC
               LIMIT ? OFFSET ?""",
            (uid, limit, offset),
        ).fetchall()

        total = conn.execute(
            "SELECT COUNT(*) FROM _points_history WHERE user_id=?", (uid,)
        ).fetchone()[0]

        history = [
            {
                "id": r[0],
                "type": r[1],
                "points": r[2],
                "balance_before": r[3],
                "balance_after": r[4],
                "feature": r[5],
                "description": r[6],
                "order_id": r[7],
                "created_at": r[8],
            }
            for r in rows
        ]
        return {"success": True, "history": history, "total": total}
    finally:
        conn.close()


def get_packages() -> list:
    """获取可用充值套餐"""
    conn = _get_db()
    try:
        rows = conn.execute(
            """SELECT id, name, points, price, bonus_points
               FROM _recharge_package
               WHERE is_active=1
               ORDER BY sort_order"""
        ).fetchall()
        return [
            {
                "id": r[0],
                "name": r[1],
                "points": r[2],
                "price_yuan": r[3] / 100,
                "bonus_points": r[4],
                "total_points": r[2] + r[4],
            }
            for r in rows
        ]
    finally:
        conn.close()


def add_bonus_points(user_id: str, points: int, reason: str = "") -> dict:
    """
    系统赠送积分（如新用户奖励、邀请奖励）
    """
    uid = user_id or _get_user_id_from_token("")
    if not uid:
        return {"success": False, "error": "未登录"}

    conn = _get_db()
    try:
        conn.execute("""
            INSERT INTO _points_account (user_id, balance, total_recharged)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                balance = balance + ?
        """, (uid, points, points, points))

        new_row = conn.execute(
            "SELECT balance FROM _points_account WHERE user_id=?", (uid,)
        ).fetchone()

        conn.execute(
            """INSERT INTO _points_history
               (user_id, type, points, balance_before, balance_after, feature, description)
               VALUES (?, 'bonus', ?, ?, ?, 'system', ?)""",
            (uid, points, (new_row[0] - points if new_row else 0), new_row[0], reason or "系统赠送")
        )
        conn.commit()
        logger.info(f"[points] Bonus {points} to {uid}: {reason}")
        return {"success": True, "points": points, "balance": new_row[0] if new_row else points}
    finally:
        conn.close()


def check_enough(feature: str) -> dict:
    """检查积分是否足够（用于 UI 显示）"""
    cost = POINTS_COST.get(feature, {}).get("points", 0)
    uid = _get_user_id_from_token("")
    if not uid:
        return {"can_use": False, "reason": "未登录", "cost": cost}

    balance = get_balance(uid).get("balance", 0)
    return {
        "can_use": balance >= cost or cost == 0,
        "balance": balance,
        "cost": cost,
        "feature": feature,
        "feature_name": POINTS_COST.get(feature, {}).get("name", feature),
    }


# 初始化
init_tables()
