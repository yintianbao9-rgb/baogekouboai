"""
支付回调 - 虎皮椒异步通知处理
POST /payment/notify 路由在 server.py 中注册
"""
import os
import json
import sqlite3
import hashlib
import traceback
import logging
from fastapi import Request

logger = logging.getLogger("notifyModule")


def _get_config(key: str) -> str:
    env = os.environ.get(key.upper())
    if env:
        return env
    db = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")
    try:
        conn = sqlite3.connect(db)
        conn.execute("PRAGMA busy_timeout = 3000")
        row = conn.execute("SELECT value FROM config WHERE key=?", (key,)).fetchone()
        conn.close()
        return row[0] if row else None
    except Exception:
        return None


async def handle_hupijiao_notify(request: Request) -> str:
    """
    虎皮椒回调：验签 → 入账积分 → 返回 "success"
    ⚠️ 必须返回 "success" 字符串，否则虎皮椒会重试
    """
    form = await request.form()
    data = dict(form)

    appkey = _get_config("hupijiao_appkey")
    if not appkey:
        logger.error("[notify] 虎皮椒 appkey 未配置")
        return "fail"

    # 验签
    recv_hash = data.pop("hash", None)
    s = "&".join(f"{k}={v}" for k, v in sorted(data.items()))
    expect_hash = hashlib.md5((s + appkey).encode("utf-8")).hexdigest()
    if recv_hash != expect_hash:
        logger.warning(f"[notify] 验签失败: recv={recv_hash} expect={expect_hash}")
        return "fail"

    # 状态判断
    if data.get("status") != "OD":
        # OD=支付成功，其他=未完成
        return "success"

    # 入账
    try:
        from pointsModule import recharge
        # 解析 trade_order_id 格式 qy<timestamp>... → 还原 package_id
        # 实际套餐 ID 在创建订单时存到 orders 表，简化做法：从 total_fee 反查
        package_id = _package_id_by_price(float(data.get("total_fee", 0)))
        if not package_id:
            logger.error(f"[notify] 未找到匹配套餐: total_fee={data.get('total_fee')}")
            return "success"  # 防止重试

        result = recharge(
            order_id=data["trade_order_id"],
            package_id=package_id,
            user_id=data.get("user_id") or None,
            actual_price=int(float(data.get("total_fee", 0)) * 100),
        )
        if result["success"]:
            logger.info(f"[notify] 入账成功: {data['trade_order_id']} → {result.get('total_points')}积分")
            return "success"
        else:
            logger.warning(f"[notify] 入账失败: {result.get('error')}")
            return "success"  # 已处理过的订单，返回 success 避免重试
    except Exception as e:
        logger.error(f"[notify] 入账异常: {e}")
        traceback.print_exc()
        return "fail"


def _package_id_by_price(price: float) -> str:
    """根据支付金额反查套餐 ID"""
    db = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")
    try:
        conn = sqlite3.connect(db)
        row = conn.execute(
            "SELECT id FROM _recharge_package WHERE price = ? AND is_active=1",
            (int(price * 100),),
        ).fetchone()
        conn.close()
        return row[0] if row else None
    except Exception:
        return None
