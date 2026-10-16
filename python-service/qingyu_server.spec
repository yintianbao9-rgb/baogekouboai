# -*- mode: python ; coding: utf-8 -*-
"""
R2-B PyInstaller onedir spec - 青羽 Python 服务打包配置

打包命令:
    pyinstaller --noconfirm --clean python-service/qingyu_server.spec

产物:
    .build/python-runtime/qingyu-python-service/qingyu-python-service  (可执行文件)
    .build/python-runtime/qingyu-python-service/_internal/...           (Python 运行时与依赖)

运行时关键约定:
  1. PyInstaller 默认把所有 .py 冻进 _internal/;但 python-service/modules/*.py 不进包,
     它们由 server.py 通过 PYTHON_MODULES_DIR 环境变量动态 import。
  2. server.py 的 get_module() 用 importlib.util.spec_from_file_location() 加载外部 .py,
     这一路径从外部 file system 读,所以 PyInstaller 不会触碰它们。
  3. 但 server.py 自己会被冻进 _internal/,所以 spec 里要包含它 + 它的直接 import (fastapi 等)。

为何用 onedir 而不是 onefile:
  - onedir 启动快,适合桌面 App 反复启停
  - 诊断日志可以单独写到 _internal/ 附近
  - 升级时只需替换主可执行文件,不用重新打包完整 runtime
"""

import os
from pathlib import Path
import sys
from PyInstaller.utils.hooks import collect_data_files

PROJECT_ROOT = Path(os.environ.get("PROJECT_ROOT", Path(SPECPATH).resolve().parent.parent)).resolve()
RUNTIME_OUTPUT = PROJECT_ROOT / ".build" / "python-runtime" / "qingyu-python-service"

block_cipher = None

a = Analysis(
    [str(PROJECT_ROOT / "python-service" / "server.py")],
    pathex=[
        str(PROJECT_ROOT / "python-service"),
        str(PROJECT_ROOT / "python-service" / "modules"),
    ],
    binaries=[],
    # faster-whisper 的 VAD ONNX 文件通过包资源路径加载；只收集该包的数据，
    # 业务模块仍由 PYTHON_MODULES_DIR 从外置文件加载。
    datas=collect_data_files("faster_whisper"),
    hiddenimports=[
        # server.py 里 importlib 间接用到
        "uvicorn",
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        # 业务模块(被 server.py 通过 dynamic import 引用)
        "apiQueueModule",
        "llmModule",
        "videoParserModule",
        "videoComposeModule",
        "heygenProviderModule",
        "openProviderModule",
        "fakeHeygenModule",
        "fakePipelineModule",
        "humanModule",
        "asrModule",
        # asrModule 在函数内延迟导入，PyInstaller 需显式收集离线 ASR 引擎。
        "faster_whisper",
        "ctranslate2",
        "voiceCloneModule",
        "voiceV2Module",
        "volcengineDhModule",
        "infinitetalkModule",
        "hdModule",
        "userModule",
        "pointsModule",
        "paymentModule",
        "notifyModule",
        "projectModule",
        "qualityCheckModule",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # R2-B §4.2:禁止默认进入 runtime 的重型依赖
        "torch",
        "torchaudio",
        "torchvision",
        "funasr",
        "modelscope",
        "transformers",
        "scipy",
        "sklearn",
        # PyPI 上不存在,在 requirements 已移除
        "volcengine_python_sdk_mas",
        # volcengineDhModule 当前只用 requests,SDK 按需再加
        "volcengine",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="qingyu-python-service",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    target_arch=None,        # 用构建时机器的架构(arm64)
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="qingyu-python-service",
)
