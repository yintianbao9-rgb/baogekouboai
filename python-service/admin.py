"""
宝哥智能体 - 管理员 CLI 工具

场景：用户扫码付款后，管理员手动给用户加积分
后期接了支付商，这工具仍可用于：手动退款 / 赠送 / 调试

用法:
    python admin.py add <user_id> <points> [--reason "理由"]
    python admin.py balance <user_id>
    python admin.py users
    python admin.py history <user_id> [--limit 20]
    python admin.py refund <order_id>
    python admin.py stats

示例:
    python admin.py add user_abc 1000 --reason "客户微信转账¥100"
    python admin.py balance user_abc
    python admin.py users
    python admin.py history user_abc --limit 5
    python admin.py stats
"""
import os
import sys
import argparse
import sqlite3
import json
from datetime import datetime

DB = os.path.expanduser("~/Library/Application Support/qingyu-clone/qingyu.db")


def _conn():
    conn = sqlite3.connect(DB)
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.row_factory = sqlite3.Row
    return conn


def cmd_add(args):
    """给用户加积分（充值 / 赠送 / 手动入账）"""
    user_id = args.user_id
    points = args.points
    reason = args.reason or "管理员手动添加"
    if points <= 0:
        print(f"❌ 积分必须 > 0（当前 {points}）")
        return
    if not args.yes:
        confirm = input(f"确认给用户 [{user_id}] 加 {points} 积分？原因：{reason} (y/n): ")
        if confirm.lower() != 'y':
            print("已取消")
            return

    conn = _conn()
    try:
        # 检查用户存在
        row = conn.execute("SELECT balance FROM _points_account WHERE user_id=?", (user_id,)).fetchone()
        if not row:
            conn.execute("INSERT INTO _points_account (user_id, balance) VALUES (?, 0)", (user_id,))
            conn.commit()
            current = 0
        else:
            current = row[0]

        new_balance = current + points
        conn.execute(
            "UPDATE _points_account SET balance=?, total_recharged=total_recharged+?, updated_at=datetime('now') WHERE user_id=?",
            (new_balance, points, user_id),
        )
        conn.execute(
            "INSERT INTO _points_history (user_id, type, points, balance_before, balance_after, feature, description) VALUES (?, 'bonus', ?, ?, ?, 'admin', ?)",
            (user_id, points, current, new_balance, reason),
        )
        conn.commit()
        print(f"✅ 成功")
        print(f"   用户: {user_id}")
        print(f"   原余额: {current}")
        print(f"   增加: +{points}")
        print(f"   新余额: {new_balance}")
    finally:
        conn.close()


def cmd_balance(args):
    """查积分余额"""
    conn = _conn()
    try:
        row = conn.execute(
            "SELECT balance, total_recharged, total_consumed, created_at, updated_at FROM _points_account WHERE user_id=?",
            (args.user_id,),
        ).fetchone()
        if not row:
            print(f"❌ 用户不存在: {args.user_id}")
            return
        print(f"用户: {args.user_id}")
        print(f"  当前余额: {row[0]}")
        print(f"  累计充值: {row[1]}")
        print(f"  累计消费: {row[2]}")
        print(f"  注册时间: {row[3]}")
        print(f"  最后更新: {row[4]}")
    finally:
        conn.close()


def cmd_users(args):
    """列出所有用户"""
    conn = _conn()
    try:
        rows = conn.execute(
            "SELECT user_id, balance, total_recharged, total_consumed, updated_at FROM _points_account ORDER BY updated_at DESC LIMIT 50"
        ).fetchall()
        if not rows:
            print("（无用户）")
            return
        print(f"{'用户ID':<25} {'余额':>8} {'累计充':>8} {'累计消':>8} {'最近活动':<20}")
        print("-" * 80)
        for r in rows:
            print(f"{r[0]:<25} {r[1]:>8} {r[2]:>8} {r[3]:>8} {r[4]:<20}")
        print(f"\n共 {len(rows)} 个用户（最多显示 50）")
    finally:
        conn.close()


def cmd_history(args):
    """查用户消费历史"""
    conn = _conn()
    try:
        rows = conn.execute(
            "SELECT type, points, balance_before, balance_after, feature, description, order_id, created_at FROM _points_history WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
            (args.user_id, args.limit),
        ).fetchall()
        if not rows:
            print(f"（用户 {args.user_id} 无历史）")
            return
        print(f"用户 [{args.user_id}] 最近 {len(rows)} 条记录:")
        print("-" * 90)
        for r in rows:
            sign = "+" if r[1] > 0 else ""
            print(f"[{r[7]}] {r[0]:<10} {sign}{r[1]:>5} 余额 {r[3]:>5}  {r[4] or '':<20} {r[5] or ''}")
    finally:
        conn.close()


def cmd_refund(args):
    """按订单号退款（积分加回）"""
    conn = _conn()
    try:
        row = conn.execute(
            "SELECT user_id, points, type FROM _points_history WHERE order_id=? AND type='recharge'",
            (args.order_id,),
        ).fetchone()
        if not row:
            print(f"❌ 找不到订单: {args.order_id}")
            return
        if not args.yes:
            confirm = input(f"确认退款订单 [{args.order_id}] 用户 [{row[0]}] 金额 {row[1]}？(y/n): ")
            if confirm.lower() != 'y':
                print("已取消")
                return
        from pointsModule import refund_points
        result = refund_points(order_id=args.order_id, user_id=row[0])
        print(f"✅ 退款结果: {result}")
    finally:
        conn.close()


def cmd_devmode(args):
    """开关开发者模式（自己测试时跳过积分扣减）"""
    conn = _conn()
    if args.on:
        conn.execute("INSERT OR REPLACE INTO config (key, value, category) VALUES ('dev_mode', '1', 'system')")
        conn.commit()
        conn.close()
        print("✅ 开发者模式已开启")
        print("   - 跳过余额检查")
        print("   - 跳过积分扣减")
        print("   - 失败不自动退分（因为没扣）")
        print("   - 你可以无限次测试所有功能")
        print()
        print("⚠️  警告：生产环境请关闭！")
        print("   关：python admin.py devmode --off")
    else:
        conn.execute("DELETE FROM config WHERE key='dev_mode'")
        conn.commit()
        conn.close()
        print("✅ 开发者模式已关闭（恢复积分扣减）")


def cmd_stats(args):
    """系统总览"""
    conn = _conn()
    try:
        users = conn.execute("SELECT COUNT(*) FROM _points_account").fetchone()[0]
        active_users = conn.execute("SELECT COUNT(*) FROM _points_account WHERE balance > 0").fetchone()[0]
        total_balance = conn.execute("SELECT COALESCE(SUM(balance), 0) FROM _points_account").fetchone()[0]
        total_recharged = conn.execute("SELECT COALESCE(SUM(total_recharged), 0) FROM _points_account").fetchone()[0]
        total_consumed = conn.execute("SELECT COALESCE(SUM(total_consumed), 0) FROM _points_account").fetchone()[0]

        print("=" * 50)
        print("📊 宝哥智能体 - 系统总览")
        print("=" * 50)
        print(f"  总用户数:     {users}")
        print(f"  有余额用户:   {active_users}")
        print(f"  流通积分总额: {total_balance}")
        print(f"  历史充值:     {total_recharged}")
        print(f"  历史消费:     {total_consumed}")
        print(f"  净收入(积分): {total_recharged - total_balance}")

        # 任务库
        job_db = os.path.expanduser("~/Library/Application Support/qingyu-clone/jobs.db")
        if os.path.exists(job_db):
            jconn = sqlite3.connect(job_db)
            total_jobs = jconn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
            success_jobs = jconn.execute("SELECT COUNT(*) FROM jobs WHERE status='succeeded'").fetchone()[0]
            failed_jobs = jconn.execute("SELECT COUNT(*) FROM jobs WHERE status='failed'").fetchone()[0]
            refunded = jconn.execute("SELECT COUNT(*) FROM jobs WHERE refunded=1").fetchone()[0]
            jconn.close()
            print()
            print(f"  任务总数:     {total_jobs}")
            print(f"  成功:         {success_jobs}")
            print(f"  失败:         {failed_jobs}")
            print(f"  失败退分:     {refunded}")
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="宝哥智能体 - 管理员 CLI")
    sub = parser.add_subparsers(dest="cmd")

    # add
    p = sub.add_parser("add", help="给用户加积分")
    p.add_argument("user_id")
    p.add_argument("points", type=int)
    p.add_argument("--reason", "-r", help="添加理由")
    p.add_argument("--yes", "-y", action="store_true", help="跳过确认")

    # balance
    p = sub.add_parser("balance", help="查用户余额")
    p.add_argument("user_id")

    # users
    p = sub.add_parser("users", help="列出所有用户")

    # history
    p = sub.add_parser("history", help="查用户历史")
    p.add_argument("user_id")
    p.add_argument("--limit", "-n", type=int, default=10)

    # refund
    p = sub.add_parser("refund", help="按订单号退款")
    p.add_argument("order_id")
    p.add_argument("--yes", "-y", action="store_true")

    # stats
    sub.add_parser("stats", help="系统总览")

    # devmode
    p = sub.add_parser("devmode", help="开关开发者模式（自己测试用）")
    p.add_argument("--on", action="store_true", help="开启")
    p.add_argument("--off", action="store_true", help="关闭")

    args = parser.parse_args()
    if not args.cmd:
        parser.print_help()
        return

    # devmode 需要特殊处理 on/off
    if args.cmd == "devmode":
        if args.on and args.off:
            print("❌ 只能选一个：--on 或 --off")
            return
        if not args.on and not args.off:
            print("❌ 必须指定 --on 或 --off")
            return
        args.on = bool(args.on)  # True=开，False=关
        cmd_devmode(args)
        return

    fn = globals().get(f"cmd_{args.cmd}")
    if not fn:
        parser.print_help()
        return
    try:
        fn(args)
    except Exception as e:
        print(f"❌ 错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
