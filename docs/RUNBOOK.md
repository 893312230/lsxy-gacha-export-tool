# RUNBOOK · 采集器使用与 M0 取证

> 当前阶段：PC 单端（Android / 小程序暂停）。PC 支持「概览 / 采集 / 我的数据 / 导出」四区，
> 自动翻阅角色+装备、灵子、奇波已在实机跑通（见 `docs/AUTO-RUN-REPORT.md`）。
> 原则：只截图 + OCR，不读内存、不碰协议、不注入；「窗口化采集」只写游戏显示配置。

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
UI 锚点齐全: 装备评分, 探索度, 探索等级, 探索记录
```

词典随游戏/仓库更新：`python tools/sync_dictionaries.py`。
卡池静态信息（概率/UP/档期）：`python tools/sync_pools.py --source <game_pools.json>` → `data/pools.json`。

## 0.1 自动翻阅（实机）

前置：游戏与工具都以**管理员**运行；游戏停在对应页面。

```bat
:: 看窗口/客户区/Unity 子窗口
python tools\auto_probe.py --list

:: 先看叠加图（不点击），确认 8 个头像、9×5 灵子、6×4 奇波
python tools\auto_probe.py --overlay --mode characters
python tools\auto_probe.py --overlay --mode souls
python tools\auto_probe.py --overlay --mode chibos

:: 实跑；--save-draft 会生成可载入 GUI 的 draft.json/capture.json
python tools\auto_probe.py --run characters --save-draft --out out\auto_runs\characters
python tools\auto_probe.py --run souls --save-draft --out out\auto_runs\souls
python tools\auto_probe.py --run chibos --save-draft --out out\auto_runs\chibos
```

GUI 内对应「采集」页：先点「初始化」捕捉窗口并识别当前界面 → 勾选采集项 → 点「开始自动采集」。
自动翻阅只点列表区；奇波不会点到底部 `总评/放生/整理/喂食`。抽卡历史会自动切 5 个卡池、逐页点下一页，页面内容重复即停。

### 0.1.1 窗口化采集（默认勾选）

采集页的「窗口化采集（固定 1600×900）」默认勾选。游戏未运行时，程序会写当前用户的 Unity 显示配置（`HKCU\Software\manjuu\AzurPromilia`）为 1600×900 窗口模式；游戏已运行且为窗口模式时，程序直接把客户区调整为 1600×900（需要管理员权限）。全屏时无法直接调整，会提示先在游戏内切换为「窗口」。取消勾选后不修改任何显示配置或窗口尺寸，可继续用 1920×1080 / 2560×1440。只写显示配置/窗口尺寸，不动游戏资源、存档或协议。

### 0.1.2 初始化与一键自动采集

1. 启动游戏并登录，停在游戏内任意界面。
2. 采集页选 Unity 窗口，点 **「初始化」**：工具截图并识别登录页/加载中/游戏内/菜单/子页面，显示在初始化卡片里。
3. 勾选数据项，点 **「开始自动采集」**。若当前在登录页，程序会自动点「开始旅程」、等待加载并关闭每日礼赠等浮层；已在游戏内则直接开始。
4. 自动流程：菜单采集 UID/昵称 → `C` 角色+装备 → 菜单→背包→灵子 → `P` 奇波 → `F3` 观测→观测详情→历史记录 → `M` 冒险地图。创号日期不采集。
5. 已采集项可点 **「重采」** 单独更新；工具先保存该域快照，成功才替换，停止/失败自动恢复。
6. 功能未解锁时该项标记「未解锁 · 待开启」并跳过，不阻塞其他域；推进主线后再重采，或点「补录」到「我的数据」手动填写。
7. 只点菜单/页签/列表/网格，不点抽卡、购买、分解、放生、整理等按钮。任一段失败会记录警告并继续；最后生成 `manifest_*.json`。

## 1. M0 取证流程（PC 客户端）

先启动游戏并登录，停在可操作界面。

### 1.0 桌面客户端（推荐）

双击 `dist\蓝色星原抽卡记录导出小工具\蓝色星原抽卡记录导出小工具.exe`，
打开 PySide6 客户端：拖入截图或点「选择截图」→ 智能识别 → 复核 → 导出。

开发模式：

```bat
python apps\desktop\main.py
```

新手路径：**概览**看完整度与待办 → **采集**选自动/手动 → **我的数据**逐项编辑 →
**导出**勾选范围、检查校验、复制/保存 JSON。

手机上传（旧 Web 页）只作为客户端「采集 → 手机上传…」的次级功能保留；
单独启动：

```bat
python apps/web_import/server.py --host 127.0.0.1 --port 8765
```

浏览器打开 http://127.0.0.1:8765 → 「Windows 直采」选游戏窗口 → 切到对应游戏页面后点按钮
（名片/角色装备/奇波灵子/探索/抽卡页）→ 最后「生成导入 JSON」。

页面内置人工兜底：
- 「角色强化等级复核」会列出已识别的角色，武器/防具 `+N` 可手动填写/修正。
同一台机器截图、识别、导出都在本机完成；手机与电脑同局域网时也可用手机上传截图。

**智能识别（推荐）**：在页面顶部「智能识别」里一次多选所有截图，服务端会自动判断
名片/角色装备/探索/背包/抽卡并分流解析。装备页通常不显示角色名，识别结果会作为
「未指定角色」出现在复核表，用下拉框选择角色即可；武器/防具 `+N` 也可手改。

装备评分说明：游戏 UI 没有官方评分，工具会按武器/防具强化等级算一个 **0~100 的自制
养成度评分**（`+80/+90` 各占 50 分），详见 `docs/EQUIPMENT-SCORE.md`。

**导出 JSON**：生成后在「导出」页复制或保存到本机；本版本不包含上传/取件码。
（`https://`，本机调试可 `http://127.0.0.1:8788`）和可选上传 Token，点上传。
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

### 1.1 名片 / 个人信息（UID、昵称）

```bat
python -I -m lsxy_capture capture-win --window 蓝色星原 --screen profile ^
  --image out\screens\profile.png --session out\capture.json
```

要看：是否识别出 `uid` / `nickname`。创号日期已从工具中移除，不再采集或提示。

### 1.2 角色-装备页（角色名 + 武器/防具强化等级）

对每个角色：打开角色详情 → 切到「装备」tab → 执行：

```bat
python -I -m lsxy_capture capture-win --window 蓝色星原 --screen equipment ^
  --image out\screens\equip_108001.png --session out\capture.json
```

要看：`character_bid`、`weapon` / `armor`（武器/防具 `+N`）。只记录实际装备的槽位；空槽保持 `null`，不再写成 `0`。`+0` 表示已装备但未强化。页面有「一键装备」锚点才视为装备页。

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
- **创号日期**：工具已移除该字段，不再采集、不再提示，也不再进入导出 JSON。
- **抽卡**：观测（F3）→ 概率说明 → 历史记录；自动翻页会切换 5 个卡池。

## 2. 生成导入 payload

```bat
python -I -m lsxy_capture build-payload out\capture.json --out out\payload.json
```

检查 `provenance.lowConfidenceFields`；低置信字段在 payload 里对应 `equipScore` / `explorations` / 计数等。

### 2.1 导出预览与维护

「导出」页有三个 tab：

- **导出设置**：范围开关、源数据摘要、校验、高级 JSON 编辑。
- **结果预览**：按玩家/角色/奇波/灵子/探索/抽卡展示最终 JSON 的结构化内容。
- **结果维护**：删除单条角色/奇波/灵子/抽卡记录，编辑玩家/角色/探索，添加词典条目，清空某域；改动只影响本次导出，可「恢复自动生成」。
- 主菜单「导出」和页面右上「结果维护」菜单可直接打开预览/维护。

复制/保存使用当前已生成的 payload，不会把未点「应用修改」的文本框内容原样保存。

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

## 5. Android / 小程序（暂停）

本版本只维护 PC 桌面端：

- Android App 与小程序对接暂时不做，不再产出 APK；
- PC 导出只生成本地 JSON，不包含小程序码、取件码或中转上传；
- 之前发布的 Android/小程序代码保留在各自仓库，仅作历史参考。
