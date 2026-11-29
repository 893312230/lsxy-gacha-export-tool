# RUNBOOK · 采集器使用与 M0 取证

> 当前阶段：Windows/Android 两端采集已可用；PC 支持「智能识别」自动分流，Android 支持逐图手选角色与强化复核。
> 原则：只截图 + OCR，不读内存、不碰协议、不注入。

## 0. 环境

```bat
cd /d D:\蓝色星原\lsxy_collector
python -m pip install -e . --no-deps          :: 已安装过可跳过
python -m pip install rapidocr_onnxruntime     :: OCR（已安装可跳过）
python -I -m lsxy_capture self-test
```

`self-test` 应输出：

```
characters  ... 24
chibos      ... 154
souls       ... 75
equipments  ... 143
anchors     ... 2683
UI 锚点齐全: 创号日期, 装备评分, 探索度, 探索等级, 探索记录
```

词典随游戏/仓库更新：`python tools/sync_dictionaries.py`。
卡池静态信息（概率/UP/档期）：`python tools/sync_pools.py --source <game_pools.json>` → `data/pools.json`。

## 1. M0 取证流程（PC 客户端）

先启动游戏并登录，停在可操作界面。

### 1.0 桌面客户端（推荐）

双击 `dist\蓝色星原抽卡记录导出小工具\蓝色星原抽卡记录导出小工具.exe`，
打开 PySide6 客户端：拖入截图或点「选择截图」→ 智能识别 → 复核 → 导出。

开发模式：

```bat
python apps\desktop\main.py
```

手机上传（旧 Web 页）只作为客户端「采集 → 手机上传…」的次级功能保留；
单独启动：

```bat
python apps/web_import/server.py --host 127.0.0.1 --port 8765
```

浏览器打开 http://127.0.0.1:8765 → 「Windows 直采」选游戏窗口 → 切到对应游戏页面后点按钮
（名片/角色装备/奇波灵子/探索/抽卡页）→ 最后「生成导入 JSON」。

页面内置人工兜底：
- 「创号日期」可直接选日期（OCR 识别不到时）；
- 「角色强化等级复核」会列出已识别的角色，武器/防具 `+N` 可手动填写/修正。
同一台机器截图、识别、导出都在本机完成；手机与电脑同局域网时也可用手机上传截图。

**智能识别（推荐）**：在页面顶部「智能识别」里一次多选所有截图，服务端会自动判断
名片/角色装备/探索/背包/抽卡并分流解析。装备页通常不显示角色名，识别结果会作为
「未指定角色」出现在复核表，用下拉框选择角色即可；武器/防具 `+N` 也可手改。

装备评分说明：游戏 UI 没有官方评分，工具会按武器/防具强化等级算一个 **0~100 的自制
养成度评分**（`+80/+90` 各占 50 分），详见 `docs/EQUIPMENT-SCORE.md`。

**上传取件码（可选）**：生成导入 JSON 后，在「上传并生成取件码」卡片填写中转地址
（`https://`，本机调试可 `http://127.0.0.1:8788`）和可选上传 Token，点上传。
生产中转地址：`https://relay.xgbd.com.cn`；上传 Token 见 `D:/蓝色星原/lsxy_relay/deploy/.env.server`。拿到 12 位码后，在小程序导入页「取件码导入」里输入；确认导入成功会删除服务器副本。
协议与字段标准见 `docs/PLAYER-UPLOAD-STANDARD.md`。

### 1.1 命令行交互式（备选）

**交互式模式**：工具会提示你打开哪一页，回车即截图识别，输入 `q` 结束当前步骤。

```bat
python -I -m lsxy_capture guided --window 蓝色星原 ^
  --session out\capture.json --payload out\payload.json --image-dir out\screens
```

步骤顺序：名片 → 角色装备（逐个，q 结束）→ 奇波 → 灵子 → 探索 → 抽卡 5 类（每类逐页，q 结束）。

也可以按下面的单屏命令逐步执行（每步都会累积到 `out/capture.json`）。

```bat
:: 找窗口
python -I -m lsxy_capture capture-win --list
```

### 1.1 名片 / 个人信息（UID、昵称、创号日期）

```bat
python -I -m lsxy_capture capture-win --window 蓝色星原 --screen profile ^
  --image out\screens\profile.png --session out\capture.json
```

要看：是否识别出 `uid` / `created_at`（创号日期）/ `nickname`。
若 `created_at` 为空，说明「创号日期」不在这个页面，把页面截图发我，M0 记录到 `docs/UI-MAP.md`。

### 1.2 角色-装备页（角色名 + 武器/防具强化等级）

对每个角色：打开角色详情 → 切到「装备」tab → 执行：

```bat
python -I -m lsxy_capture capture-win --window 蓝色星原 --screen equipment ^
  --image out\screens\equip_108001.png --session out\capture.json
```

要看：`character_bid`、`weapon` / `armor`（武器/防具 `+N`）。装备页 5 个槽都为空时会识别为 `0/0`（页面有「一键装备」锚点）；若为 `null`，说明当前不是装备页或截图没截到该按钮。

### 1.3 奇波 / 灵子数量

打开奇波图鉴（或背包）→ 执行 `--screen bag`；再打开灵子图鉴/背包 → 再执行一次。
要看：`{"characters":..,"chibos":..,"souls":..}` 是否为页面上的拥有数。

### 1.4 探索

打开大地图/探索页 → `--screen exploration`。
要看：`percent`（探索度）、`level`（探索等级）、`regions[]`（是否分区）。

### 1.5 抽卡历史（5 类 × 每页）

每个分类每一页执行一次（`--tab` 可省略，页面里的卡池名会带出分类）：

```bat
python -I -m lsxy_capture capture-win --window 蓝色星原 --screen gacha ^
  --image out\screens\gacha_xianding_p1.png --session out\capture.json
```

5 类：`弦定观测` / `羁点观测` / `新手观测` / `角色常驻` / `灵子常驻`。

## 1.6 M0 实测要点（2026-11-28）

- **角色装备**：装备 tab **没有装备评分**，只有武器/防具强化 `+N` 和属性；按决定用强化等级入库。
  装备 tab 不显示角色名，采集时在页面「角色名」输入框手填（如 忒拉拉），否则会记为未知角色。
- **灵子**：背包 → 灵子，页面「类型」选「灵子」，解析 `库存X/Y`（本账号 37）。
- **探索**：`M` 打开冒险地图 → 点右侧「探索度 lvN」按钮 → 面板显示各子区域 `探索度N%`（本账号雾叶密林 0%、倚风林地 0%、狼嚎平原 1%，`LV.0`）。
- **奇波**：奇波小屋 01 当前 4 只，02 为空；`7/30` 是好感不是总数。图鉴入口当前进度未找到，先用小屋数量手填；图鉴解锁后改为已拥有种类数。
- **创号日期**：当前进度未解锁入口，先手填或留空；等页面解锁后再补锚点。
- **抽卡**：观测（F3）→ 概率说明 → 历史记录，版式与 Android 一致。

## 2. 生成导入 payload

```bat
python -I -m lsxy_capture build-payload out\capture.json --out out\payload.json
```

检查 `provenance.lowConfidenceFields`；低置信字段在 payload 里对应 `playerCreatedAt` / `equipScore` / `explorations` / 计数等。

## 3. 离线回归

```bat
python -I -m pytest -q
:: 真实截图 OCR（可选）
set LSXY_RUN_OCR=1
python -I -m pytest tests/test_integration_ocr.py -q
```

已有验证：
- 抽卡页 OCR fixture（5 行）→ 名称/星级/卡池/时间/纠错（禁呢→禁呪）；
- 角色详情真实截图（1920x1080）→ UID `10000000001`、角色 `忒拉拉/108001`、六维（生命 454 / 攻击 115 / 防御 19 / 破韧 375 / 暴击 5.0% / 超限 37）。

## 4. 故障排查

| 现象 | 处理 |
|---|---|
| 未找到窗口 | 用 `--list` 看标题；`--window <片段>` 指定 |
| 截图为黑 | 游戏改「无边框窗口」；或让游戏窗口在前台 |
| 自动点击无效 / 光标不动 | 官方启动器与游戏以管理员运行，UIPI 会拦截普通权限进程的模拟输入；**手动导航不受影响**。用提权代理（`tools/elev_agent.py`）启动后可点击启动器按钮，也可在游戏内点击/按键；按键需完整 40 字节 `INPUT` 联合体（`MOUSEINPUT/KEYBDINPUT/HARDWAREINPUT`），32 字节的旧结构会被静默丢弃 |
| OCR 很慢 | 首次加载模型约 2~3s；单张 1080p 约 2~10s（CPU） |
| UID 识别错 | `--uid` 手动指定；检查左下角是否被遮挡 |
| 强化等级为空 | 确认在「装备」tab，且截图包含右下「一键装备」按钮；空槽应识别为 `+0` |
| 探索度为多区域 | 把探索页截图发我，M0 确认 `mapId` 映射 |

## 5. Android（M4 首版已可用）

App 源码：`D:\lsxy_gacha_app`（Flutter 3.32 + ML Kit 中文 OCR，本机识别）。
首页 →「玩家资料采集」：名片 / 角色装备 / 奇波 / 灵子 / 探索，逐分区选截图后生成导入 JSON
（与桌面采集器同一契约，可粘贴到小程序导入页）。

```bat
cd /d D:\lsxy_gacha_app
flutter pub get
flutter analyze
flutter test
flutter build apk --release
```

- 目前是"玩家自己截图 → App 本机 OCR"，不通过 adb、不注入游戏。
- 下一步可选：MediaProjection 自动截屏（仍需玩家授权），在 MuMu 上开发测试。
- 模拟器只用于开发测试 Android App 本身，不承担数据采集。
