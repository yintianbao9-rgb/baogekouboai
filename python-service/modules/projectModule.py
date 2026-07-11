"""
项目数据模块 - 按新文档第十五章

6 张表:
  - projects: 项目元数据
  - scripts:  脚本/文案
  - audio_assets: TTS 音频
  - video_avatars: 数字人形象
  - generate_jobs: 生成任务(扩展 apiQueueModule 的 jobs 表,按 project 关联)
  - export_assets: 成片

数据库:~/Library/Application Support/qingyu-clone/projects.db
与 qingyu.db(用户/积分)和 jobs.db(队列)隔离
"""
import os
import json
import sqlite3
import uuid
import time
import logging
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("projectModule")

_DEFAULT_APP_DATA = os.path.expanduser(
    "~/Library/Application Support/qingyu-clone"
)
APP_DATA_DIR = os.environ.get("QINGYU_APP_DATA_DIR", _DEFAULT_APP_DATA)
PROJECT_DB = os.environ.get(
    "QINGYU_PROJECT_DB",
    os.path.join(APP_DATA_DIR, "projects.db"),
)

# ─── 项目本地目录规范(第十八章) ─────────────────────
PROJECTS_DIR = os.path.join(APP_DATA_DIR, "projects")
ASSETS_DIR = os.path.join(APP_DATA_DIR, "assets")
CACHE_DIR = os.path.join(APP_DATA_DIR, "cache")
LOGS_DIR = os.path.join(APP_DATA_DIR, "logs")

for d in [APP_DATA_DIR, PROJECTS_DIR, ASSETS_DIR, CACHE_DIR, LOGS_DIR]:
    os.makedirs(d, exist_ok=True)


def _db() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(PROJECT_DB) or ".", exist_ok=True)
    conn = sqlite3.connect(PROJECT_DB)
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.row_factory = sqlite3.Row
    return conn


# 测试可调用：清掉路径缓存，重新读环境变量
def reset_db_path():
    global PROJECT_DB, APP_DATA_DIR, PROJECTS_DIR, ASSETS_DIR, CACHE_DIR, LOGS_DIR
    APP_DATA_DIR = os.environ.get("QINGYU_APP_DATA_DIR", _DEFAULT_APP_DATA)
    PROJECT_DB = os.environ.get(
        "QINGYU_PROJECT_DB",
        os.path.join(APP_DATA_DIR, "projects.db"),
    )
    PROJECTS_DIR = os.path.join(APP_DATA_DIR, "projects")
    ASSETS_DIR = os.path.join(APP_DATA_DIR, "assets")
    CACHE_DIR = os.path.join(APP_DATA_DIR, "cache")
    LOGS_DIR = os.path.join(APP_DATA_DIR, "logs")


# ─── 初始化(7 张表) ─────────────────────────────
def _init():
    conn = _db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            source_type TEXT,                    -- douyin_url/local_video/topic_text/audio_file
            source_url TEXT,
            source_local_path TEXT,
            status TEXT DEFAULT 'draft',         -- draft/processing/completed/failed
            selected_template_id TEXT,
            industry TEXT,
            duration_target INTEGER DEFAULT 60,
            cover_path TEXT,
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now')),
            finished_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_projects_status ON projects(status);
        CREATE INDEX IF NOT EXISTS idx_projects_created ON projects(created_at);

        CREATE TABLE IF NOT EXISTS scripts (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            original_text TEXT,
            rewritten_text TEXT,
            strategy TEXT,                        -- hook_strengthen/shorten_60s/oral/etc.
            language TEXT DEFAULT 'zh-CN',
            estimated_duration REAL,
            risk_words TEXT,                      -- JSON array
            score_hook REAL,
            score_oral REAL,
            score_density REAL,
            score_conversion REAL,
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_scripts_project ON scripts(project_id);

        CREATE TABLE IF NOT EXISTS audio_assets (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            voice_id TEXT,
            provider TEXT,                        -- minimax/aliyun/volcengine
            text TEXT,
            emotion TEXT,
            emotion_weight REAL,
            speed REAL DEFAULT 1.0,
            pitch INTEGER DEFAULT 0,
            duration REAL,
            file_path TEXT,
            status TEXT DEFAULT 'pending',        -- pending/success/failed
            error TEXT,
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_audio_project ON audio_assets(project_id);

        CREATE TABLE IF NOT EXISTS video_avatars (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            type TEXT DEFAULT 'builtin',          -- builtin/user_uploaded/custom_trained
            preview_url TEXT,
            file_path TEXT,                       -- 本地视频/图片路径
            supports_transparent INTEGER DEFAULT 0,
            recommended_voice_ids TEXT,           -- JSON array
            recommended_backgrounds TEXT,         -- JSON array
            recommended_subtitle_styles TEXT,     -- JSON array
            tags TEXT,                            -- JSON array
            industry TEXT,
            user_id TEXT,                         -- builtin 为空
            is_builtin INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_avatars_type ON video_avatars(type);
        CREATE INDEX IF NOT EXISTS idx_avatars_user ON video_avatars(user_id);
        CREATE INDEX IF NOT EXISTS idx_avatars_builtin ON video_avatars(is_builtin);

        CREATE TABLE IF NOT EXISTS generate_jobs (
            id TEXT PRIMARY KEY,
            project_id TEXT,                      -- 关联到 projects(可选)
            parent_job_id TEXT,                   -- 多步任务串联
            type TEXT NOT NULL,                   -- avatar_video/avatar_video_export/asr/llm_rewrite
            provider TEXT,                        -- aliyun720/volcengine_dh/sadtalker
            status TEXT DEFAULT 'created',        -- created/queued/running/succeeded/failed/cancelled/expired
            progress INTEGER DEFAULT 0,           -- 0-100
            progress_msg TEXT,
            input_json TEXT,
            output_json TEXT,
            output_file TEXT,
            error TEXT,
            engines_tried TEXT,                   -- JSON array
            retry_count INTEGER DEFAULT 0,
            max_retries INTEGER DEFAULT 1,
            user_id TEXT,
            cost_points INTEGER DEFAULT 0,
            refunded INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now')),
            finished_at TEXT,
            FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_jobs_project ON generate_jobs(project_id);
        CREATE INDEX IF NOT EXISTS idx_jobs_status ON generate_jobs(status);
        CREATE INDEX IF NOT EXISTS idx_jobs_created ON generate_jobs(created_at);

        CREATE TABLE IF NOT EXISTS export_assets (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            video_path TEXT,
            cover_path TEXT,
            resolution TEXT,                      -- 1080x1920 / 1920x1080 / 1080x1080
            fps INTEGER DEFAULT 30,
            duration REAL,
            has_subtitle INTEGER DEFAULT 0,
            has_bgm INTEGER DEFAULT 0,
            subtitle_style_id TEXT,
            bgm_id TEXT,
            file_size INTEGER,
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_exports_project ON export_assets(project_id);

        -- 素材库引用(避免重复下载)
        CREATE TABLE IF NOT EXISTS asset_refs (
            id TEXT PRIMARY KEY,
            asset_type TEXT NOT NULL,             -- voice/avatar/background/bgm/subtitle_style/cover_template
            asset_id TEXT NOT NULL,
            source TEXT,                          -- builtin/remote/local
            local_path TEXT,
            metadata_json TEXT,
            version TEXT,
            created_at TEXT DEFAULT (datetime('now')),
            UNIQUE(asset_type, asset_id)
        );
    """)
    conn.commit()
    conn.close()


_init()


# ─── 工具 ────────────────────────────────────────
def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _id(prefix: str) -> str:
    return f"{prefix}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"


def _row_to_dict(row) -> dict:
    if row is None:
        return None
    d = dict(row)
    # 反序列化 JSON 字段
    for k in ("risk_words", "recommended_voice_ids", "recommended_backgrounds",
              "recommended_subtitle_styles", "tags", "input_json", "output_json",
              "engines_tried", "metadata_json"):
        if k in d and d[k]:
            try:
                d[k] = json.loads(d[k])
            except (TypeError, json.JSONDecodeError):
                pass
    return d


# ─── Project CRUD ──────────────────────────────────
def createProject(
    name: str,
    source_type: str = "topic_text",
    source_url: str = "",
    source_local_path: str = "",
    industry: str = "",
    duration_target: int = 60,
    selected_template_id: str = "",
) -> dict:
    """创建项目,同时建项目目录"""
    pid = _id("project")
    conn = _db()
    conn.execute(
        """INSERT INTO projects
           (id, name, source_type, source_url, source_local_path,
            industry, duration_target, selected_template_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (pid, name, source_type, source_url, source_local_path,
         industry, duration_target, selected_template_id),
    )
    conn.commit()
    conn.close()

    # 按第十八章建项目目录
    proj_dir = Path(PROJECTS_DIR) / pid
    for sub in ["source", "scripts", "audio", "avatar-video", "subtitles",
                "covers", "exports"]:
        (proj_dir / sub).mkdir(parents=True, exist_ok=True)
    # 写 project.json
    (proj_dir / "project.json").write_text(
        json.dumps({
            "id": pid, "name": name,
            "sourceType": source_type, "sourceUrl": source_url,
            "industry": industry, "durationTarget": duration_target,
            "createdAt": _now(), "updatedAt": _now(),
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return getProject(pid)


def getProject(project_id: str) -> dict:
    conn = _db()
    row = conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    conn.close()
    return _row_to_dict(row)


def listProjects(status: str = None, limit: int = 50) -> list:
    conn = _db()
    if status:
        rows = conn.execute(
            "SELECT * FROM projects WHERE status=? ORDER BY updated_at DESC LIMIT ?",
            (status, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM projects ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    conn.close()
    return [_row_to_dict(r) for r in rows]


def updateProject(project_id: str, **fields) -> dict:
    fields["updated_at"] = _now()
    if "status" in fields and fields["status"] in ("completed", "failed"):
        fields["finished_at"] = _now()
    if not fields:
        return getProject(project_id)
    set_clause = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [project_id]
    conn = _db()
    conn.execute(f"UPDATE projects SET {set_clause} WHERE id=?", vals)
    conn.commit()
    conn.close()
    return getProject(project_id)


def deleteProject(project_id: str) -> dict:
    """删除项目(DB 行 + 目录)"""
    import shutil
    conn = _db()
    conn.execute("DELETE FROM projects WHERE id=?", (project_id,))
    conn.commit()
    conn.close()
    proj_dir = Path(PROJECTS_DIR) / project_id
    if proj_dir.exists():
        try:
            shutil.rmtree(proj_dir)
        except Exception as e:
            logger.warning(f"[projectModule] 删除项目目录失败: {e}")
    return {"success": True, "project_id": project_id}


# ─── Script CRUD ──────────────────────────────────
def saveScript(
    project_id: str,
    original_text: str = "",
    rewritten_text: str = "",
    strategy: str = "",
    language: str = "zh-CN",
    estimated_duration: float = 0,
    risk_words: list = None,
    score_hook: float = 0,
    score_oral: float = 0,
    score_density: float = 0,
    score_conversion: float = 0,
) -> dict:
    conn = _db()
    existing = conn.execute(
        "SELECT id FROM scripts WHERE project_id=? ORDER BY created_at DESC LIMIT 1",
        (project_id,),
    ).fetchone()
    if existing:
        sid = existing["id"]
        conn.execute(
            """UPDATE scripts SET
               original_text=?, rewritten_text=?, strategy=?, language=?,
               estimated_duration=?, risk_words=?,
               score_hook=?, score_oral=?, score_density=?, score_conversion=?,
               updated_at=?
               WHERE id=?""",
            (original_text, rewritten_text, strategy, language,
             estimated_duration, json.dumps(risk_words or [], ensure_ascii=False),
             score_hook, score_oral, score_density, score_conversion,
             _now(), sid),
        )
    else:
        sid = _id("script")
        conn.execute(
            """INSERT INTO scripts
               (id, project_id, original_text, rewritten_text, strategy, language,
                estimated_duration, risk_words, score_hook, score_oral,
                score_density, score_conversion)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (sid, project_id, original_text, rewritten_text, strategy, language,
             estimated_duration, json.dumps(risk_words or [], ensure_ascii=False),
             score_hook, score_oral, score_density, score_conversion),
        )
    conn.commit()
    conn.close()
    return getScript(sid)


def getScript(script_id: str) -> dict:
    conn = _db()
    row = conn.execute("SELECT * FROM scripts WHERE id=?", (script_id,)).fetchone()
    conn.close()
    return _row_to_dict(row)


def getLatestScript(project_id: str) -> dict:
    conn = _db()
    row = conn.execute(
        "SELECT * FROM scripts WHERE project_id=? ORDER BY created_at DESC LIMIT 1",
        (project_id,),
    ).fetchone()
    conn.close()
    return _row_to_dict(row)


# ─── AudioAsset CRUD ────────────────────────────────
def saveAudioAsset(
    project_id: str,
    voice_id: str,
    provider: str,
    text: str,
    file_path: str,
    duration: float = 0,
    emotion: str = "",
    emotion_weight: float = 0,
    speed: float = 1.0,
    pitch: int = 0,
    status: str = "success",
    error: str = "",
) -> dict:
    aid = _id("audio")
    conn = _db()
    conn.execute(
        """INSERT INTO audio_assets
           (id, project_id, voice_id, provider, text, file_path, duration,
            emotion, emotion_weight, speed, pitch, status, error)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (aid, project_id, voice_id, provider, text, file_path, duration,
         emotion, emotion_weight, speed, pitch, status, error),
    )
    conn.commit()
    conn.close()
    return getAudioAsset(aid)


def getAudioAsset(audio_id: str) -> dict:
    conn = _db()
    row = conn.execute("SELECT * FROM audio_assets WHERE id=?", (audio_id,)).fetchone()
    conn.close()
    return _row_to_dict(row)


def listAudioAssets(project_id: str) -> list:
    conn = _db()
    rows = conn.execute(
        "SELECT * FROM audio_assets WHERE project_id=? ORDER BY created_at DESC",
        (project_id,),
    ).fetchall()
    conn.close()
    return [_row_to_dict(r) for r in rows]


# ─── VideoAvatar CRUD ──────────────────────────────
def saveAvatar(
    name: str,
    avatar_type: str = "builtin",
    preview_url: str = "",
    file_path: str = "",
    supports_transparent: bool = False,
    recommended_voice_ids: list = None,
    recommended_backgrounds: list = None,
    recommended_subtitle_styles: list = None,
    tags: list = None,
    industry: str = "",
    user_id: str = "",
    is_builtin: bool = False,
) -> dict:
    aid = _id("avatar")
    conn = _db()
    conn.execute(
        """INSERT INTO video_avatars
           (id, name, type, preview_url, file_path, supports_transparent,
            recommended_voice_ids, recommended_backgrounds,
            recommended_subtitle_styles, tags, industry, user_id, is_builtin)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (aid, name, avatar_type, preview_url, file_path,
         int(supports_transparent),
         json.dumps(recommended_voice_ids or []),
         json.dumps(recommended_backgrounds or []),
         json.dumps(recommended_subtitle_styles or []),
         json.dumps(tags or []),
         industry, user_id, int(is_builtin)),
    )
    conn.commit()
    conn.close()
    return getAvatar(aid)


def getAvatar(avatar_id: str) -> dict:
    conn = _db()
    row = conn.execute("SELECT * FROM video_avatars WHERE id=?", (avatar_id,)).fetchone()
    conn.close()
    return _row_to_dict(row)


def listAvatars(
    avatar_type: str = None,
    user_id: str = None,
    industry: str = None,
    builtin_only: bool = False,
) -> list:
    conn = _db()
    sql = "SELECT * FROM video_avatars WHERE 1=1"
    args = []
    if builtin_only:
        sql += " AND is_builtin=1"
    if avatar_type:
        sql += " AND type=?"
        args.append(avatar_type)
    if user_id:
        sql += " AND (user_id=? OR user_id='') AND is_builtin=0"
        args.append(user_id)
    if industry:
        sql += " AND industry LIKE ?"
        args.append(f"%{industry}%")
    sql += " ORDER BY is_builtin DESC, created_at DESC"
    rows = conn.execute(sql, args).fetchall()
    conn.close()
    return [_row_to_dict(r) for r in rows]


# ─── GenerateJob CRUD(对接 apiQueueModule) ──────────
def createJob(
    project_id: str,
    job_type: str,
    provider: str = "",
    input_data: dict = None,
    parent_job_id: str = "",
    user_id: str = "",
    cost_points: int = 0,
    max_retries: int = 1,
) -> dict:
    """创建 generate_job 记录,状态 created"""
    jid = _id("job")
    conn = _db()
    conn.execute(
        """INSERT INTO generate_jobs
           (id, project_id, parent_job_id, type, provider, status,
            input_json, engines_tried, user_id, cost_points, max_retries)
           VALUES (?, ?, ?, ?, ?, 'created', ?, ?, ?, ?, ?)""",
        (jid, project_id, parent_job_id, job_type, provider,
         json.dumps(input_data or {}, ensure_ascii=False),
         json.dumps([], ensure_ascii=False),
         user_id, cost_points, max_retries),
    )
    conn.commit()
    conn.close()
    return getJob(jid)


def updateJobStatus(
    job_id: str,
    status: str,
    progress: int = None,
    progress_msg: str = None,
    output_file: str = None,
    output_data: dict = None,
    error: str = None,
    engine: str = None,
    engines_tried: list = None,
    increment_retry: bool = False,
) -> dict:
    """更新任务状态(7 状态:created/queued/running/succeeded/failed/cancelled/expired)"""
    fields = {"status": status, "updated_at": _now()}
    if progress is not None:
        fields["progress"] = progress
    if progress_msg is not None:
        fields["progress_msg"] = progress_msg
    if output_file is not None:
        fields["output_file"] = output_file
    if output_data is not None:
        fields["output_json"] = json.dumps(output_data, ensure_ascii=False)
    if error is not None:
        fields["error"] = error
    if engine is not None:
        fields["provider"] = engine
    if engines_tried is not None:
        fields["engines_tried"] = json.dumps(engines_tried, ensure_ascii=False)
    if status in ("succeeded", "failed", "cancelled", "expired"):
        fields["finished_at"] = _now()
    if status == "succeeded" and progress is None:
        fields["progress"] = 100

    if increment_retry:
        conn = _db()
        conn.execute(
            "UPDATE generate_jobs SET retry_count = retry_count + 1 WHERE id=?",
            (job_id,),
        )
        conn.commit()
        conn.close()

    set_clause = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [job_id]
    conn = _db()
    conn.execute(f"UPDATE generate_jobs SET {set_clause} WHERE id=?", vals)
    conn.commit()
    conn.close()
    return getJob(job_id)


def getJob(job_id: str) -> dict:
    conn = _db()
    row = conn.execute("SELECT * FROM generate_jobs WHERE id=?", (job_id,)).fetchone()
    conn.close()
    return _row_to_dict(row)


def listJobsByProject(project_id: str) -> list:
    conn = _db()
    rows = conn.execute(
        "SELECT * FROM generate_jobs WHERE project_id=? ORDER BY created_at DESC",
        (project_id,),
    ).fetchall()
    conn.close()
    return [_row_to_dict(r) for r in rows]


# ─── ExportAsset CRUD ─────────────────────────────
def saveExportAsset(
    project_id: str,
    video_path: str,
    cover_path: str = "",
    resolution: str = "1080x1920",
    fps: int = 30,
    duration: float = 0,
    has_subtitle: bool = False,
    has_bgm: bool = False,
    subtitle_style_id: str = "",
    bgm_id: str = "",
    file_size: int = 0,
) -> dict:
    eid = _id("export")
    conn = _db()
    conn.execute(
        """INSERT INTO export_assets
           (id, project_id, video_path, cover_path, resolution, fps, duration,
            has_subtitle, has_bgm, subtitle_style_id, bgm_id, file_size)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (eid, project_id, video_path, cover_path, resolution, fps, duration,
         int(has_subtitle), int(has_bgm), subtitle_style_id, bgm_id, file_size),
    )
    conn.commit()
    conn.close()
    return getExportAsset(eid)


def getExportAsset(export_id: str) -> dict:
    conn = _db()
    row = conn.execute("SELECT * FROM export_assets WHERE id=?", (export_id,)).fetchone()
    conn.close()
    return _row_to_dict(row)


def listExportAssets(project_id: str) -> list:
    conn = _db()
    rows = conn.execute(
        "SELECT * FROM export_assets WHERE project_id=? ORDER BY created_at DESC",
        (project_id,),
    ).fetchall()
    conn.close()
    return [_row_to_dict(r) for r in rows]


# ─── 顶层项目快照(第十四章页面用) ────────────────────
def getProjectSnapshot(project_id: str) -> dict:
    """返回项目的完整快照(用于页面渲染)"""
    proj = getProject(project_id)
    if not proj:
        return None
    return {
        "project": proj,
        "script": getLatestScript(project_id),
        "audios": listAudioAssets(project_id),
        "jobs": listJobsByProject(project_id),
        "exports": listExportAssets(project_id),
    }


# ─── 健康检查 ─────────────────────────────────────
def health() -> dict:
    conn = _db()
    counts = {
        "projects": conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0],
        "scripts": conn.execute("SELECT COUNT(*) FROM scripts").fetchone()[0],
        "audios": conn.execute("SELECT COUNT(*) FROM audio_assets").fetchone()[0],
        "avatars_builtin": conn.execute("SELECT COUNT(*) FROM video_avatars WHERE is_builtin=1").fetchone()[0],
        "avatars_user": conn.execute("SELECT COUNT(*) FROM video_avatars WHERE is_builtin=0").fetchone()[0],
        "jobs": conn.execute("SELECT COUNT(*) FROM generate_jobs").fetchone()[0],
        "exports": conn.execute("SELECT COUNT(*) FROM export_assets").fetchone()[0],
    }
    conn.close()
    return {
        "success": True,
        "db_path": PROJECT_DB,
        "projects_dir": PROJECTS_DIR,
        "counts": counts,
    }
