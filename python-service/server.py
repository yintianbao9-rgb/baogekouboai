"""
宝哥智能体 - Python AI 服务
FastAPI 服务器，通过 HTTP 与 Electron 主进程通信
启动: python server.py --port 15888
"""
import sys
import os
import json
import argparse
import logging
import multiprocessing
import traceback
import importlib
import shutil
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
import uvicorn

# ─── 日志配置 ────────────────────────────────────
LOG_DIR = Path(os.environ.get("LOG_DIR", Path.home() / "Library/Logs/qingyu-clone"))
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(LOG_DIR / "python-service.log", encoding="utf-8"),
        logging.StreamHandler(sys.stderr),
    ],
)
logger = logging.getLogger("python-service")

# PyInstaller 下 faster-whisper/onnxruntime 会创建 multiprocessing 子进程。
# 没有这个兼容钩子时，子进程会把内部参数交给本服务的 argparse 并立即退出。
multiprocessing.freeze_support()

app = FastAPI(title="QingYu AI Service")

# ─── CORS：仅允许本地 Electron 应用访问 ──────────────
ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:5174",
    "file://",
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# 模块目录
MODULES_DIR = Path(os.environ.get("PYTHON_MODULES_DIR", Path(__file__).parent / "modules"))
MODULES_DIR.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(MODULES_DIR))
sys.path.insert(0, str(MODULES_DIR.parent))

# 缓存已加载的模块
_loaded_modules = {}


class CallRequest(BaseModel):
    moduleName: str
    functionName: str
    params: dict = {}


def get_module(module_name: str):
    """动态加载 Python 模块（检测文件变化自动重载）"""
    module_file = MODULES_DIR / f"{module_name}.py"
    if not module_file.exists():
        raise HTTPException(404, f"Module not found: {module_name}")

    mtime = module_file.stat().st_mtime
    if module_name in _loaded_modules:
        cached_mtime, cached_module = _loaded_modules[module_name]
        if mtime == cached_mtime:
            return cached_module

    try:
        logger.info(f"[server] Loading module: {module_name}")
        spec = importlib.util.spec_from_file_location(module_name, module_file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _loaded_modules[module_name] = (mtime, module)
        logger.info(f"[server] Module loaded: {module_name}")
        return module
    except Exception as e:
        logger.error(f"[server] Failed to load module {module_name}: {e}")
        raise HTTPException(500, f"Failed to load module {module_name}: {str(e)}")


@app.post("/call")
async def call_module(req: CallRequest):
    """通用调用接口 - 与 preload.js 的 python.call() 对应"""
    logger.info(f"[call] {req.moduleName}.{req.functionName}({list(req.params.keys())})")
    try:
        module = get_module(req.moduleName)
        func = getattr(module, req.functionName, None)
        if func is None:
            raise HTTPException(404, f"Function not found: {req.moduleName}.{req.functionName}")
        result = func(**req.params)
        logger.info(f"[call] {req.moduleName}.{req.functionName} → OK")
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[call] {req.moduleName}.{req.functionName}: {e}")
        traceback.print_exc()
        raise HTTPException(500, f"Error: {str(e)}")


@app.post("/transcribe-upload")
async def transcribe_upload(file: UploadFile = File(...)):
    """浏览器预览上传本地音视频文件并提取逐字稿。"""
    suffix = Path(file.filename or "upload.mp4").suffix or ".mp4"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp_path = tmp.name
        shutil.copyfileobj(file.file, tmp)
    try:
        module = get_module("videoParserModule")
        result = module.transcribe_file(tmp_path)
        return result
    except Exception as e:
        logger.error(f"[upload] transcribe_upload: {e}")
        traceback.print_exc()
        raise HTTPException(500, f"Error: {str(e)}")
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


# ─── 任务队列（前端轮询用） ─────────────────────
class QueueSubmitRequest(BaseModel):
    feature: str
    params: dict
    user_id: str = None
    primary_engine: str = None
    cost_points: int = 0


class QueueQueryRequest(BaseModel):
    task_id: str


@app.post("/queue/submit")
async def queue_submit(req: QueueSubmitRequest):
    """提交异步任务，立即返回 task_id"""
    try:
        from apiQueueModule import submit_job
        return submit_job(
            feature=req.feature,
            params=req.params,
            user_id=req.user_id,
            primary_engine=req.primary_engine,
            cost_points=req.cost_points,
        )
    except Exception as e:
        logger.error(f"[queue] submit: {e}")
        traceback.print_exc()
        raise HTTPException(500, f"Error: {str(e)}")


@app.get("/queue/status/{task_id}")
async def queue_status(task_id: str):
    """查询任务状态（前端轮询用）"""
    try:
        from apiQueueModule import get_job
        return get_job(task_id)
    except Exception as e:
        logger.error(f"[queue] status: {e}")
        raise HTTPException(500, f"Error: {str(e)}")


@app.post("/queue/cancel/{task_id}")
async def queue_cancel(task_id: str, request: Request):
    """请求取消任务(已 ended 的会失败)"""
    try:
        from apiQueueModule import cancel_job
        body = {}
        try:
            body = await request.json()
        except Exception:
            body = {}
        return cancel_job(task_id, reason=body.get("reason", "用户取消"))
    except Exception as e:
        logger.error(f"[queue] cancel: {e}")
        raise HTTPException(500, f"Error: {str(e)}")


@app.post("/queue/expire-stale")
async def queue_expire(max_hours: int = 24):
    """清理超时任务(管理用)"""
    try:
        from apiQueueModule import expire_old_jobs
        return expire_old_jobs(max_hours=max_hours)
    except Exception as e:
        logger.error(f"[queue] expire: {e}")
        raise HTTPException(500, f"Error: {str(e)}")


@app.get("/queue/progress-stage")
async def queue_progress_stage(progress: int):
    """根据进度返回阶段描述(前端进度条分段显示)"""
    try:
        from apiQueueModule import _progress_stage
        return {"progress": progress, "stage": _progress_stage(progress)}
    except Exception as e:
        raise HTTPException(500, f"Error: {str(e)}")


@app.get("/queue/list")
async def queue_list(user_id: str = None, limit: int = 20):
    """列出用户任务"""
    try:
        from apiQueueModule import list_jobs
        return list_jobs(user_id=user_id, limit=limit)
    except Exception as e:
        logger.error(f"[queue] list: {e}")
        raise HTTPException(500, f"Error: {str(e)}")


# ─── 支付回调 ─────────────────────
@app.post("/payment/notify")
async def payment_notify(request: Request):
    """虎皮椒支付回调"""
    from notifyModule import handle_hupijiao_notify
    result = await handle_hupijiao_notify(request)
    from fastapi.responses import PlainTextResponse
    return PlainTextResponse(content=result)


@app.post("/payment/create")
async def payment_create(req: CallRequest):
    """通用调用接口 - 创建支付订单"""
    try:
        module = get_module(req.moduleName)
        func = getattr(module, req.functionName, None)
        if func is None:
            raise HTTPException(404, f"Function not found: {req.moduleName}.{req.functionName}")
        return func(**req.params)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[payment] create: {e}")
        traceback.print_exc()
        raise HTTPException(500, f"Error: {str(e)}")


@app.get("/health")
async def health():
    """健康检查 - R2-D §6.1: 必须返回青羽服务签名,否则其它进程占端口会被误认。"""
    modules = [f.stem for f in MODULES_DIR.glob("*.py") if not f.name.startswith("_")]
    return {
        "status": "ready",
        "service": "qingyu-python-service",
        "api_version": 1,
        "modules": modules,
        "runtime": "embedded" if getattr(sys, "frozen", False) else "dev",
        "modules_dir": str(MODULES_DIR),
    }


@app.get("/modules")
async def list_modules():
    """列出所有可用模块"""
    modules = []
    for f in MODULES_DIR.glob("*.py"):
        if f.name.startswith("_"):
            continue
        modules.append({"name": f.stem, "path": str(f)})
    return modules


@app.get("/media")
async def serve_media(path: str):
    """本地开发预览生成的音频/视频文件。仅绑定 127.0.0.1 使用。"""
    if not path:
        raise HTTPException(400, "path 不能为空")
    file_path = Path(path).expanduser().resolve()
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(404, f"文件不存在: {file_path}")
    if file_path.suffix.lower() not in {".mp3", ".wav", ".m4a", ".aac", ".mp4", ".mov", ".webm"}:
        raise HTTPException(403, "不支持预览该文件类型")
    return FileResponse(str(file_path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=15888)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()

    logger.info(f"[Python Service] Modules dir: {MODULES_DIR}")
    logger.info(f"[Python Service] Log dir: {LOG_DIR}")
    logger.info(f"[Python Service] Starting on {args.host}:{args.port}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
