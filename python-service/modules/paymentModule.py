"""
虎皮椒支付 - 个人开发者首选
https://www.xunhupay.com

无需营业执照，一个 API 同时支持支付宝+微信，T+1 结算
"""
import os
import json
import time
import uuid
import sqlite3
import requests
import logging
import hashlib
from urllib.parse import urlencode

logger = logging.getLogger("paymentModule")

HUBIJIAO_URL = "https://api.xunhupay.com/payment/create"
HUBIJIAO_QUERY_URL = "https://api.xunhupay.com/payment/query"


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
    except Exception as e:
        logger.warning(f"[payment] 读 {key} 失败: {e}")
        return None


def create_hupijiao_order(
    package_id: str,
    pay_type: str = "alipay",  # alipay / wechat
    user_id: str = None,
) -> dict:
    """
    创建虎皮椒支付订单，返回支付 URL + 订单号
    前端拿到 pay_url 后生成二维码或跳转
    """
    appid = _get_config("hupijiao_appid")
    appkey = _get_config("hupijiao_appkey")
    if not appid or not appkey:
        raise RuntimeError("请先在设置页面配置虎皮椒 APPID 和 APPKEY")

    # 查套餐
    from pointsModule import get_packages
    pkg = next((p for p in get_packages() if p["id"] == package_id), None)
    if not pkg:
        raise RuntimeError(f"套餐不存在: {package_id}")

    order_id = f"qy{int(time.time())}{uuid.uuid4().hex[:6]}"
    price = pkg["price_yuan"]

    payload = {
        "version": "1.1",
        "appid": appid,
        "trade_order_id": order_id,
        "total_fee": f"{price:.2f}",
        "title": f"宝哥智能体-{pkg['name']}",
        "type": pay_type,
        "notify_url": _get_config("hupijiao_notify_url") or "http://127.0.0.1:15888/payment/notify",
        "return_url": "app://recharge-success",
        "user_id": user_id or "anonymous",
    }

    # 签名
    payload["hash"] = _sign_hupijiao(payload, appkey)

    resp = requests.post(HUBIJIAO_URL, data=payload, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    if data.get("errcode") != 0:
        raise RuntimeError(f"虎皮椒下单失败: {data.get('errmsg', data)}")

    return {
        "success": True,
        "order_id": order_id,
        "pay_url": data["data"]["pay_url"],
        "package_id": package_id,
        "package_name": pkg["name"],
        "price": price,
        "pay_type": pay_type,
    }


def query_order(order_id: str) -> dict:
    """查询订单支付状态"""
    appid = _get_config("hupijiao_appid")
    appkey = _get_config("hupijiao_appkey")
    if not appid or not appkey:
        raise RuntimeError("虎皮椒未配置")

    payload = {
        "version": "1.1",
        "appid": appid,
        "trade_order_id": order_id,
    }
    payload["hash"] = _sign_hupijiao(payload, appkey)

    resp = requests.post(HUBIJIAO_QUERY_URL, data=payload, timeout=20)
    resp.raise_for_status()
    return resp.json()


def _sign_hupijiao(params: dict, appkey: str) -> str:
    """虎皮椒签名：去除 hash/sign/appkey 后按 key 排序拼接 + MD5"""
    s = "&".join(
        f"{k}={v}" for k, v in sorted(params.items())
        if k not in ("hash", "sign", "appkey")
    )
    return hashlib.md5((s + appkey).encode("utf-8")).hexdigest()


# ─── 主动退款（虎皮椒支持） ─────────────────────
def refund_order(order_id: str, refund_fee: float = None) -> dict:
    """主动退款（虎皮椒需在后台开权限）"""
    raise NotImplementedError("请联系虎皮椒客服开退款 API 权限后启用")
