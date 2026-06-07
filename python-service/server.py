"""
宝哥智能体 - Python AI 服务
FastAPI 服务器，通过 HTTP 与 Electron 主进程通信
启动: python server.py --port 15888
"""
import sys
import os
import json
import argparse
import traceback
import importlib
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn

app = FastAPI(title="QingYu AI Service")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# 模块目录
MODULES_DIR = Path(os.environ.get("PYTHON_MODULES_DIR", Path(__file__).parent / "modules"))
MODULES_DIR.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(MODULES_DIR.parent))

# 缓存已加载的模块
_loaded_modules = {}


class CallRequest(BaseModel):
    moduleName: str
    functionName: str
    params: dict = {}


def get_module(module_name: str):
    """动态加载 Python 模块"""
    if module_name in _loaded_modules:
        return _loaded_modules[module_name]

    module_file = MODULES_DIR / f"{module_name}.py"
    if not module_file.exists():
        raise HTTPException(404, f"Module not found: {module_name}")

    try:
        spec = importlib.util.spec_from_file_location(module_name, module_file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _loaded_modules[module_name] = module
        return module
    except Exception as e:
        raise HTTPException(500, f"Failed to load module {module_name}: {str(e)}")


@app.post("/call")
async def call_module(req: CallRequest):
    """通用调用接口 - 与 preload.js 的 python.call() 对应"""
    try:
        module = get_module(req.moduleName)
        func = getattr(module, req.functionName, None)
        if func is None:
            raise HTTPException(404, f"Function not found: {req.moduleName}.{req.functionName}")
        result = func(**req.params)
        return result
    except HTTPException:
        raise
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(500, f"Error: {str(e)}")


@app.get("/health")
async def health():
    """健康检查"""
    modules = [f.stem for f in MODULES_DIR.glob("*.py") if not f.name.startswith("_")]
    return {"status": "ready", "modules": modules}


@app.get("/modules")
async def list_modules():
    """列出所有可用模块"""
    modules = []
    for f in MODULES_DIR.glob("*.py"):
        if f.name.startswith("_"):
            continue
        modules.append({"name": f.stem, "path": str(f)})
    return modules


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=15888)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()

    print(f"[Python Service] Modules dir: {MODULES_DIR}")
    print(f"[Python Service] Starting on {args.host}:{args.port}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
