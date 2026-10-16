"""
R1 测试 fixtures - 所有数据库相关测试共享一套隔离策略

策略:
  1. 用 QINGYU_APP_DATA_DIR + tmp_path 给每个测试一个干净的数据库目录
  2. 在测试 session 内 monkey-patch 所有模块的 _DEFAULT_APP_DATA + 数据库常量
  3. fixture 结束后自动还原(用 monkeypatch),不污染正式数据
  4. 不写 ~/Library/Application Support/...
"""
from __future__ import annotations

import os
import sys
import importlib
from pathlib import Path

import pytest


# 把 modules/ 加入 sys.path,允许测试 import 模块
HERE = Path(__file__).resolve().parent
MODULES_DIR = HERE.parent / "modules"
if str(MODULES_DIR) not in sys.path:
    sys.path.insert(0, str(MODULES_DIR))
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))


# 需要被隔离的模块 - (module_name, db_constants_list)
_DB_MODULES = [
    ("apiQueueModule", ["JOB_DB", "APP_DATA_DIR"]),
    ("pointsModule", ["DB_PATH", "APP_DATA_DIR"]),
    ("userModule", ["DB_PATH", "APP_DATA_DIR"]),
    ("heygenProviderModule", ["PROVIDER_DB", "APP_DATA_DIR"]),
    ("openProviderModule", ["PROVIDER_DB", "APP_DATA_DIR"]),
    ("fakeHeygenModule", ["APP_DATA_DIR"]),
    ("projectModule", ["PROJECT_DB", "APP_DATA_DIR"]),
]


@pytest.fixture
def isolated_app_data(monkeypatch, tmp_path):
    """
    给一个干净的 APP_DATA_DIR,所有 *_Module 的数据库都写到 tmp_path 下。

    用法:
        def test_xxx(isolated_app_data):
            import apiQueueModule
            apiQueueModule.submit_job(...)
            # 所有 *_db() 都写到 tmp_path 下的子目录
    """
    app_data = tmp_path / "app_data"
    app_data.mkdir()
    fake_fixture = tmp_path / "fake_fixtures"
    fake_fixture.mkdir()

    # 先设置环境变量,然后强制 reload 各模块(确保 _init 跑在 tmp 上)
    monkeypatch.setenv("QINGYU_APP_DATA_DIR", str(app_data))
    monkeypatch.setenv("QINGYU_JOB_DB", str(app_data / "jobs.db"))
    monkeypatch.setenv("QINGYU_MAIN_DB", str(app_data / "qingyu.db"))
    monkeypatch.setenv("QINGYU_PROVIDER_DB", str(app_data / "provider_accounts.db"))
    monkeypatch.setenv("QINGYU_PROJECT_DB", str(app_data / "projects.db"))
    monkeypatch.setenv("QINGYU_FAKE_FIXTURE_DIR", str(fake_fixture))

    reloaded = {}
    for mod_name, _ in _DB_MODULES:
        # 强制 reload,让 _DEFAULT_APP_DATA 在导入时被新值替换
        if mod_name in sys.modules:
            importlib.reload(sys.modules[mod_name])
        else:
            importlib.import_module(mod_name)
        # 触发各模块的 reset_db_path (有些模块从 _DEFAULT_APP_DATA 读取)
        mod = sys.modules.get(mod_name)
        if mod and hasattr(mod, "reset_db_path"):
            mod.reset_db_path()
        reloaded[mod_name] = mod

    try:
        yield {
            "app_data": app_data,
            "fake_fixture": fake_fixture,
            "modules": reloaded,
            "tmp_path": tmp_path,
        }
    finally:
        # 模块常量在 importlib.reload 后不会随环境变量自动恢复。
        # 先还原 monkeypatch，再让每个模块重新读取原始环境，避免测试结束后
        # 仍指向已经被 pytest 删除的 tmp_path。
        monkeypatch.undo()
        for mod in reloaded.values():
            if mod and hasattr(mod, "reset_db_path"):
                mod.reset_db_path()


@pytest.fixture
def capture_jobs_db(monkeypatch):
    """
    不开 QINGYU_* 环境变量时,把正式 jobs.db 的记录数先记录下来,
    测试结束时再校验一次。用于"测试前后正式 jobs.db 记录数不变"验收。
    """
    default_app = os.path.expanduser("~/Library/Application Support/qingyu-clone")
    db_path = Path(default_app) / "jobs.db"

    def _count():
        if not db_path.exists():
            return 0
        import sqlite3
        conn = sqlite3.connect(str(db_path))
        try:
            row = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()
            return int(row[0] or 0)
        finally:
            conn.close()

    before = _count()
    yield {"db_path": db_path, "before": before, "count_jobs": _count}
    after = _count()
    if before != after:
        raise AssertionError(
            f"正式 jobs.db 记录数被污染: before={before}, after={after}\n"
            f"db_path: {db_path}"
        )
