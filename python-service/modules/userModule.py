"""
用户与会员系统 - 本地认证 + 激活码激活

功能：
  - 用户注册（邮箱 + 密码）
  - 用户登录（返回 JWT token）
  - 激活码激活（绑定 VIP 时长）
  - 密码重置（发送重置码）
  - VIP 状态查询

激活码格式：XXXX-XXXX-XXXX-XXXX（16位，分4组）
有效期时长由激活码面值决定（见 ACTIVATION_CODES 表）
"""
import re
import os
import sqlite3
import hashlib
import secrets
import time
import logging
import json
from datetime import datetime, timedelta

logger = logging.getLogger("userModule")

# ─── 路径 ──────────────────────────────────────────
_DEFAULT_APP_DATA = os.path.expanduser(
    "~/Library/Application Support/qingyu-clone"
)
APP_DATA_DIR = os.environ.get("QINGYU_APP_DATA_DIR", _DEFAULT_APP_DATA)
DB_PATH = os.environ.get(
    "QINGYU_MAIN_DB",
    os.path.join(APP_DATA_DIR, "qingyu.db"),
)


def reset_db_path():
    """测试和打包运行时可重新读取统一的数据目录。"""
    global APP_DATA_DIR, DB_PATH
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


def _hash_password(password: str, salt: str = None) -> tuple:
    """返回 (hash, salt)"""
    if salt is None:
        salt = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000)
    return h.hex(), salt


def _verify_password(password: str, hash_hex: str, salt: str) -> bool:
    h, _ = _hash_password(password, salt)
    return h == hash_hex


def _generate_token(user_id: str, expires_hours: int = 720) -> str:
    """生成简单 token（user_id + expiry + 签名）"""
    expiry = int(time.time()) + expires_hours * 3600
    raw = f"{user_id}:{expiry}:{secrets.token_hex(8)}"
    sig = hashlib.sha256((f"{user_id}:{expiry}" + _get_secret()).encode()).hexdigest()[:16]
    import base64
    return base64.urlsafe_b64encode(
        f"{user_id}:{expiry}:{sig}".encode()
    ).decode()


def _verify_token(token: str) -> dict:
    """验证 token，返回 user_id 或 None"""
    try:
        import base64
        raw = base64.urlsafe_b64decode(token.encode()).decode()
        user_id, expiry, sig = raw.split(":")
        if int(time.time()) > int(expiry):
            return None
        check = hashlib.sha256((f"{user_id}:{expiry}" + _get_secret()).encode()).hexdigest()[:16]
        if check != sig:
            return None
        return {"user_id": user_id}
    except Exception:
        return None


def _get_secret() -> str:
    """应用内密钥（防止伪造 token）"""
    key_path = os.path.join(APP_DATA_DIR, ".auth_key")
    if os.path.exists(key_path):
        return open(key_path).read().strip()
    secret = secrets.token_hex(32)
    os.makedirs(os.path.dirname(key_path), exist_ok=True)
    open(key_path, "w").write(secret)
    os.chmod(key_path, 0o600)
    return secret


# ─── 数据库初始化 ───────────────────────────────────
def init_tables():
    """确保 user / activation_code 表存在"""
    conn = _get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS _user (
            id TEXT PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            password_salt TEXT NOT NULL,
            username TEXT,
            is_vip INTEGER DEFAULT 0,
            vip_expire_at TEXT,
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS _activation_code (
            code TEXT PRIMARY KEY,
            plan_name TEXT,
            days INTEGER,
            is_used INTEGER DEFAULT 0,
            used_by TEXT,
            used_at TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS _reset_code (
            code TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            is_used INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now'))
        );
    """)
    conn.close()
    logger.info("[user] Tables initialized")


# ─── 公开 API ──────────────────────────────────────

def register(email: str, password: str, username: str = "") -> dict:
    """
    注册新用户

    返回:
        {"success": True, "token": "...", "user": {...}}
        或
        {"success": False, "error": "..."}
    """
    init_tables()

    email = email.strip().lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        return {"success": False, "error": "请输入有效的邮箱地址"}

    if len(password) < 6:
        return {"success": False, "error": "密码长度至少 6 位"}

    conn = _get_db()
    try:
        # 检查邮箱是否已存在
        existing = conn.execute(
            "SELECT id FROM _user WHERE email = ?", (email,)
        ).fetchone()
        if existing:
            return {"success": False, "error": "该邮箱已注册，请直接登录"}

        user_id = secrets.token_hex(16)
        hash_hex, salt = _hash_password(password)
        token = _generate_token(user_id)

        conn.execute(
            """INSERT INTO _user (id, email, password_hash, password_salt, username)
               VALUES (?, ?, ?, ?, ?)""",
            (user_id, email, hash_hex, salt, username or email.split("@")[0]),
        )
        conn.commit()

        user = {
            "id": user_id,
            "email": email,
            "username": username or email.split("@")[0],
            "is_vip": False,
            "vip_expire_at": None,
        }
        logger.info(f"[user] Registered: {email}")
        return {"success": True, "token": token, "user": user}

    except Exception as e:
        logger.error(f"[user] Register error: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def login(email: str, password: str) -> dict:
    """
    登录

    返回:
        {"success": True, "token": "...", "user": {...}}
        或
        {"success": False, "error": "用户名或密码错误"}
    """
    init_tables()

    email = email.strip().lower()
    conn = _get_db()
    try:
        row = conn.execute(
            "SELECT id, email, password_hash, password_salt, username, "
            "is_vip, vip_expire_at FROM _user WHERE email = ?",
            (email,),
        ).fetchone()

        if not row:
            return {"success": False, "error": "用户名或密码错误"}

        user_id, db_email, hash_hex, salt, username, is_vip, expire_at = row

        if not _verify_password(password, hash_hex, salt):
            return {"success": False, "error": "用户名或密码错误"}

        # 检查 VIP 是否过期
        if is_vip and expire_at:
            expire_dt = datetime.fromisoformat(expire_at)
            if datetime.now() > expire_dt:
                # 自动降级
                conn.execute(
                    "UPDATE _user SET is_vip=0 WHERE id=?", (user_id,)
                )
                conn.commit()
                is_vip = 0
                expire_at = None

        token = _generate_token(user_id)
        user = {
            "id": user_id,
            "email": db_email,
            "username": username or db_email.split("@")[0],
            "is_vip": bool(is_vip),
            "vip_expire_at": expire_at,
        }
        logger.info(f"[user] Logged in: {email} VIP={is_vip}")
        return {"success": True, "token": token, "user": user}

    except Exception as e:
        logger.error(f"[user] Login error: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def activate(code: str, token: str = "") -> dict:
    """
    激活码激活会员

    激活码格式: XXXX-XXXX-XXXX-XXXX
    也支持无 token 调用（通过 admin 码激活）
    """
    init_tables()

    code = code.strip().upper().replace("-", "").replace(" ", "")
    if len(code) != 16:
        return {"success": False, "error": "激活码格式错误，应为 XXXX-XXXX-XXXX-XXXX"}

    conn = _get_db()
    try:
        # 查找激活码
        row = conn.execute(
            "SELECT code, plan_name, days, is_used FROM _activation_code WHERE code=?",
            (code,),
        ).fetchone()

        if not row:
            # 激活码不存在，尝试内置码
            days = _check_builtin_code(code)
            plan_name = "体验版"
            is_used = False
        else:
            code_val, plan_name, days, is_used = row

        if is_used:
            return {"success": False, "error": "该激活码已被使用"}

        # 查找用户
        user_id = None
        if token:
            payload = _verify_token(token)
            if payload:
                user_id = payload["user_id"]
        else:
            return {"success": False, "error": "请先登录后再激活"}

        # 计算到期时间
        now = datetime.now()
        expire_at = (now + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")

        # 获取用户当前 VIP 状态（叠加）
        user_row = conn.execute(
            "SELECT is_vip, vip_expire_at FROM _user WHERE id=?",
            (user_id,),
        ).fetchone()
        if user_row and user_row[0]:
            current_expire = datetime.fromisoformat(user_row[1])
            if current_expire > now:
                expire_at = (current_expire + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")

        conn.execute(
            "UPDATE _user SET is_vip=1, vip_expire_at=? WHERE id=?",
            (expire_at, user_id),
        )
        if row:
            conn.execute(
                "UPDATE _activation_code SET is_used=1, used_by=?, used_at=? WHERE code=?",
                (user_id, now.isoformat(), code),
            )
        conn.commit()

        logger.info(f"[user] Activated VIP for {user_id}: {plan_name} {days}天")
        return {
            "success": True,
            "plan_name": plan_name,
            "days": days,
            "expire_at": expire_at,
        }

    except Exception as e:
        logger.error(f"[user] Activate error: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def _check_builtin_code(code: str) -> int:
    """内置激活码（可在线下分发）"""
    # 格式: 前4位是有效期天数
    BUILTIN_CODES = {
        "VIPTRIAL001": 7,     # 7天体验
        "VIPBASIC003": 30,     # 30天基础版
        "VIPPRO0060": 90,     # 90天专业版
        "VIPENTER36": 365,    # 365天企业版
    }
    return BUILTIN_CODES.get(code.upper(), 0)


def get_profile(token: str) -> dict:
    """获取用户资料（需要 token）"""
    payload = _verify_token(token)
    if not payload:
        return {"success": False, "error": "token 无效或已过期"}

    conn = _get_db()
    try:
        row = conn.execute(
            "SELECT id, email, username, is_vip, vip_expire_at, created_at FROM _user WHERE id=?",
            (payload["user_id"],),
        ).fetchone()
        if not row:
            return {"success": False, "error": "用户不存在"}

        uid, email, username, is_vip, expire_at, created_at = row
        return {
            "success": True,
            "user": {
                "id": uid,
                "email": email,
                "username": username or email.split("@")[0],
                "is_vip": bool(is_vip),
                "vip_expire_at": expire_at,
                "created_at": created_at,
            },
        }
    finally:
        conn.close()


def update_profile(token: str, username: str = None) -> dict:
    """更新用户资料"""
    payload = _verify_token(token)
    if not payload:
        return {"success": False, "error": "token 无效"}

    conn = _get_db()
    try:
        if username:
            conn.execute(
                "UPDATE _user SET username=?, updated_at=datetime('now') WHERE id=?",
                (username, payload["user_id"]),
            )
        conn.commit()
        return get_profile(token)
    finally:
        conn.close()


def update_password(token: str, current_password: str, new_password: str) -> dict:
    """修改密码"""
    payload = _verify_token(token)
    if not payload:
        return {"success": False, "error": "token 无效"}

    if len(new_password) < 6:
        return {"success": False, "error": "新密码长度至少 6 位"}

    conn = _get_db()
    try:
        row = conn.execute(
            "SELECT password_hash, password_salt FROM _user WHERE id=?",
            (payload["user_id"],),
        ).fetchone()
        if not _verify_password(current_password, row[0], row[1]):
            return {"success": False, "error": "当前密码错误"}

        new_hash, new_salt = _hash_password(new_password)
        conn.execute(
            "UPDATE _user SET password_hash=?, password_salt=?, updated_at=datetime('now') WHERE id=?",
            (new_hash, new_salt, payload["user_id"]),
        )
        conn.commit()
        logger.info(f"[user] Password updated for {payload['user_id']}")
        return {"success": True}
    finally:
        conn.close()


def send_reset_code(email: str) -> dict:
    """发送密码重置码（模拟，实际应发邮件）"""
    init_tables()
    email = email.strip().lower()

    conn = _get_db()
    try:
        user_row = conn.execute(
            "SELECT id FROM _user WHERE email=?", (email,)
        ).fetchone()
        if not user_row:
            # 故意说发送成功，防止邮箱枚举攻击
            return {"success": True, "message": "如果邮箱存在，重置码已发送"}

        user_id = user_row[0]
        code = secrets.token_hex(4)[:8].upper()
        expires_at = (datetime.now() + timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S")

        conn.execute(
            "INSERT OR REPLACE INTO _reset_code (code, user_id, expires_at) VALUES (?, ?, ?)",
            (code, user_id, expires_at),
        )
        conn.commit()

        # TODO: 实际应发邮件，此处打印到日志
        logger.info(f"[user] Reset code for {email}: {code}")
        return {
            "success": True,
            # 测试环境直接返回验证码
            "debug_code": code,
            "message": "如果邮箱存在，重置码已发送"
        }
    finally:
        conn.close()


def reset_password(email: str, code: str, new_password: str) -> dict:
    """用重置码重置密码"""
    init_tables()
    if len(new_password) < 6:
        return {"success": False, "error": "密码长度至少 6 位"}

    conn = _get_db()
    try:
        row = conn.execute(
            "SELECT user_id FROM _reset_code WHERE code=? AND is_used=0 AND expires_at > datetime('now')",
            (code.strip().upper(),),
        ).fetchone()
        if not row:
            return {"success": False, "error": "重置码无效或已过期"}

        user_id = row[0]
        new_hash, new_salt = _hash_password(new_password)
        conn.execute(
            "UPDATE _user SET password_hash=?, password_salt=?, updated_at=datetime('now') WHERE id=?",
            (new_hash, new_salt, user_id),
        )
        conn.execute("UPDATE _reset_code SET is_used=1 WHERE code=?", (code,))
        conn.commit()
        logger.info(f"[user] Password reset for user {user_id}")
        return {"success": True}
    finally:
        conn.close()


def generate_activation_codes(count: int = 1, plan_name: str = "月度会员", days: int = 30) -> list:
    """
    生成激活码（供管理员使用）
    返回生成的激活码列表
    """
    init_tables()
    codes = []
    conn = _get_db()
    try:
        for _ in range(count):
            raw = secrets.token_hex(8)[:16].upper()
            formatted = f"{raw[:4]}-{raw[4:8]}-{raw[8:12]}-{raw[12:16]}"
            conn.execute(
                "INSERT OR IGNORE INTO _activation_code (code, plan_name, days) VALUES (?, ?, ?)",
                (formatted.replace("-", ""), plan_name, days),
            )
            codes.append(formatted)
        conn.commit()
        logger.info(f"[user] Generated {count} activation codes: {plan_name} {days}天")
        return codes
    finally:
        conn.close()


def verify_vip(token: str) -> dict:
    """检查 VIP 状态（用于权限拦截）"""
    payload = _verify_token(token)
    if not payload:
        return {"is_vip": False, "reason": "not_logged_in"}

    conn = _get_db()
    try:
        row = conn.execute(
            "SELECT is_vip, vip_expire_at FROM _user WHERE id=?",
            (payload["user_id"],),
        ).fetchone()
        if not row:
            return {"is_vip": False, "reason": "user_not_found"}

        is_vip, expire_at = row
        if is_vip and expire_at:
            expire_dt = datetime.fromisoformat(expire_at)
            if datetime.now() > expire_dt:
                return {"is_vip": False, "reason": "expired", "expire_at": expire_at}

        return {"is_vip": bool(is_vip), "expire_at": expire_at}
    finally:
        conn.close()


# 初始化表
init_tables()
