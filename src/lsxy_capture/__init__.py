"""蓝色星原玩家数据采集核心。

设计约束（见 docs/PLAN.md）：
- 只读屏幕（窗口截图 / MediaProjection 录屏），不读游戏内存、不碰网络协议；
- 解析结果统一落到 ``capture.json``（schema/capture.schema.json），再归一化成
  星原工坊的导入 payload；
- 词典与文本锚点来自解包产物，随游戏版本重建。
"""

from __future__ import annotations

__version__ = "0.9.1"
SCHEMA_ID = "lsxy-capture/1"

__all__ = ["__version__", "SCHEMA_ID"]
