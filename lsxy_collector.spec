# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec：蓝色星原抽卡记录导出小工具（PySide6 客户端，onedir）。

只打包采集/OCR/导入，不含任何游戏协议/注入组件。
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files

ROOT = Path(SPECPATH)
APP_NAME = "蓝色星原抽卡记录导出小工具"

datas = [
    (str(ROOT / "data" / "dictionaries"), "data/dictionaries"),
    (str(ROOT / "data" / "pools.json"), "data"),
    (str(ROOT / "assets"), "assets"),
    (str(ROOT / "src" / "lsxy_capture" / "web"), "lsxy_capture/web"),
]
binaries = []
hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
]

# OCR 引擎与手机上传依赖的数据/动态库；不要 collect_all("onnxruntime")，
# 否则会把 transformers/quantization/tools 以及 pandas/scipy 一起带进来。
for package in ("onnxocr", "rapidocr_onnxruntime", "onnxruntime", "fastapi", "pydantic", "opencc"):
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
        datas += pkg_datas
        binaries += pkg_binaries
        hiddenimports += pkg_hidden
    except Exception:
        pass

datas += collect_data_files("rapidfuzz")

# collect_all 会把用不到的模型/工具/翻译一起带进来；按路径裁剪。
DROP_PARTS = (
    "onnxocr/fonts/",
    "onnxocr/models/ppocrv5/",
    "onnxruntime/transformers",
    "onnxruntime/quantization",
    "onnxruntime/tools",
    "pyside6/qt6quick",
    "pyside6/qt6qml",
    "pyside6/qt6pdf",
    "opencv_videoio_ffmpeg",
)


def _norm(entry):
    return str(entry[0]).replace("\\", "/").lower()


def _keep(entry):
    src = _norm(entry)
    if "pyside6/translations/" in src:
        return "_zh_cn.qm" in src
    return not any(part in src for part in DROP_PARTS)


datas = [item for item in datas if _keep(item)]
binaries = [item for item in binaries if _keep(item)]

excludes = [
    "pydivert",
    "matplotlib",
    "IPython",
    "tkinter",
    "scipy",
    "pandas",
    "onnxruntime.transformers",
    "onnxruntime.quantization",
    "onnxruntime.tools",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtQuick",
    "PySide6.QtQml",
    "PySide6.Qt3DCore",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtMultimedia",
    "PySide6.QtPdf",
    "PySide6.QtTest",
]

a = Analysis(
    [str(ROOT / "apps" / "desktop" / "main.py")],
    pathex=[str(ROOT / "src"), str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

# 第三方 hook 会在 Analysis 阶段继续追加 DLL/数据；再筛一次。
a.binaries = [item for item in a.binaries if _keep(item)]
a.datas = [item for item in a.datas if _keep(item)]

pyz = PYZ(a.pure)

import os

COMMON = dict(
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "icon.ico"),
    version=str(ROOT / "assets" / "version_info.txt"),
)

if os.environ.get("LSXY_ONEFILE") == "1":
    # 便携单文件（启动时解包，速度略慢）
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], **COMMON)
else:
    # 默认：onedir，启动快，也便于替换 Qt 动态库（LGPL）。
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **COMMON)
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=APP_NAME)

