# 第三方组件与许可

本项目以 MIT 许可证开源（见 `LICENSE`）。打包产物包含以下第三方组件，
其许可证与版权归各自作者所有。发布二进制时请保留本文件。

## 桌面客户端

| 组件 | 许可证 | 说明 / 链接 |
|---|---|---|
| PySide6 / Qt 6 | LGPL-3.0 | GUI 框架。本项目以动态链接方式使用；onedir 目录中的 Qt DLL 可由用户替换。https://www.qt.io/ |
| onnxocr-ppocrv6 | Apache-2.0 | PP-OCRv6 small ONNX 推理封装，wheel 内自带模型。https://github.com/ok-oldking/OnnxOCR |
| PaddleOCR 模型（PP-OCRv6 small） | Apache-2.0 | 文字检测/识别模型。https://github.com/PaddlePaddle/PaddleOCR |
| RapidOCR / rapidocr_onnxruntime | Apache-2.0 | 回退 OCR 引擎（PP-OCRv4 mobile）。https://github.com/RapidAI/RapidOCR |
| ONNX Runtime | MIT | https://github.com/microsoft/onnxruntime |
| OpenCV | Apache-2.0 | 图像处理（opencv-python-headless）。https://opencv.org/ |
| NumPy | BSD-3-Clause | https://numpy.org/ |
| Pillow | HPND | https://python-pillow.org/ |
| RapidFuzz | MIT | 词典纠错。https://github.com/rapidfuzz/RapidFuzz |
| OpenCC / opencc-python-reimplemented | Apache-2.0 | 繁转简。https://github.com/BYVoid/OpenCC |
| FastAPI | MIT | 手机上传本地服务。https://fastapi.tiangolo.com/ |
| Uvicorn | BSD-3-Clause | https://www.uvicorn.org/ |
| Pydantic | MIT | https://docs.pydantic.dev/ |
| python-multipart | Apache-2.0 | 表单解析。 |
| Segno | BSD-3-Clause | 手机上传二维码。https://github.com/heuer/segno |
| PyInstaller | GPL-2.0 with exception | 仅用于打包，不修改其源码。https://pyinstaller.org/ |

## Android 客户端（`D:\lsxy_gacha_app`）

| 组件 | 许可证 | 说明 |
|---|---|---|
| Flutter / Dart | BSD-3-Clause | UI 框架 |
| google_mlkit_text_recognition | Apache-2.0 | ML Kit 中文 OCR（本机模型） |
| file_picker / image_picker / path_provider / share_plus | BSD/MIT | 各自仓库 |

## 素材与数据

- 程序图标为「星原工坊」项目原创罗盘素材（`docs/certification/avatar-xingyuan-field-v1-512.png`）。
- 角色/灵子/装备名称词典与卡池静态信息来自游戏客户端解包与官方公告，
  仅用于玩家自查数据导入；游戏素材版权归蛮啾网络与《蓝色星原：旅谣》各权利方所有。
- 本项目不包含游戏客户端文件、不绕过登录、不读取游戏内存或协议。
