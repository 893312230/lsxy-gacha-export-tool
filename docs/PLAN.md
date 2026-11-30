# 蓝色星原 · 玩家数据采集方案（v0.3 提案）

> 目标：为小程序「星原工坊」导入玩家资料、抽卡与装备评分，提供**不封号、快捷、可随游戏更新维护**的采集方案。
> 本文件是实施前给你确认的提案；确认后按第 9 节里程碑落地到本目录。
>
> **v0.3 修订（2026-11-28）**：按你的更正，Windows 与 Android 是**两条并行的"玩家侧导入/导出"链路**：Windows 链路在 PC 客户端上开发测试；Android 链路在安卓模拟器（MuMu）上开发测试。**adb 不作为导入/导出的实现**（仅开发期装包/看日志用）。两条链路都只做"屏幕只读采集 + 本地识别 + 导入导出"，不碰游戏协议、不读内存、不注入。

---

## 0. 结论（TL;DR）

1. **三条需求都有"零协议接触"的可行路径**。客户端静态文本表里已确认存在 `创号日期`、`装备评分：83`、`探索度`、`探索等级`、`探索记录` 等 UI 文案（`E:\ap_extract\wiki_site\static_text_keys.json`），配合截图 + OCR + 图标/词典，即可采集全部字段，全程不读内存、不碰网络协议、不注入进程。
2. **默认方案：UI 只读采集**（工具只截图和识别，用户手动导航或可选自动点击）。
3. **协议抓包（现有 `collect-gate`）只作为"深度模式"**：它能拿到精确 `record_id`、服务端保底计数等 UI 不显示的数据，但它是登录握手中间人，服务端可见异常（无效帧、机器速度查询、会话密钥不符），是封号风险的主要来源。
4. **平台 = 两条并行的玩家侧工具**：
   - **Windows 玩家**：桌面端导入/导出工具，读取 PC 游戏窗口截图；在 PC 上开发测试（主链路，先做）。
   - **Android 玩家**：Android 端导入/导出 App（本机 `MediaProjection` 截屏 + 本地 OCR），在 **MuMu 模拟器**上开发测试；无需 root，**不走 adb 采集**。
   - **iOS**：暂不做独立工具；玩家手动截图 → 在 Web/小程序导入页识别导入（可选后续）。
   - 两条链路的采集都只发生在**玩家自己的设备**上、由玩家显式授权（窗口截图/系统录屏），不使用 adb 从外部抓取。
5. **更新适配**：实体字典/图标/文本锚点全部来自现有解包流水线，游戏更新后自动重建；UI 用「文本锚点 + 版本化布局档 + 校准向导」适配，OCR 语料做版本回归。

**核实状态**（本提案为静态分析产出，未启动游戏）：

- 已核实（静态）：UI 文案（`创号日期`/`装备评分`/`探索度`/`探索等级`/`探索记录`）、角色页截图、协议字段与 opcode、小程序导入契约、现有工具能力。
- 待核实（运行时，M0 用一次实机截图确认）：上述文案所在的具体页面与显示形态（尤其是「探索度」是全局还是分区、「装备评分」是角色总分还是单件）。

---

## 1. 需求与数据来源矩阵

| # | 需求字段 | 游戏内 UI（安全） | 协议字段（深度模式） | 公开数据 | 采集方式 | 备注 |
|---|---|---|---|---|---|---|
| 1.1 | 玩家 UID | 各界面左下角 `UID:10000000001`；名片 | `SCEnterGame.player_id` + `SCEnterGame.global_zone_id`；UID=(zone<<32\|pid) | — | OCR 常驻角标 | 截图已验证 |
| 1.2 | 昵称 | 名片 | `PlayerBasicInfo.name`(bytes) | — | OCR | |
| 1.3 | 入坑时间 | 名片类页面「**创号日期**」（静态文本已确认存在，待定位到具体页面） | `PlayerBasicInfo.regtm`(int32 unix) | — | OCR 日期 | 若 UI 不可得：手动填一次 / 用最早抽卡时间推算并标注 |
| 1.4 | 角色数量 + 拥有角色 | 角色列表（可逐页）/ 图鉴（已拥有筛选） | `PlayerData.heros_info.heros[]`：`conf_id`(bid)、`hero_lv`、`hero_star`、`hero_rank`、`hero_grade` | — | OCR 名字+星级，按角色词典映射 bid | 列表页实测存在（`roster_00.png`） |
| 1.5 | 奇波数量 | 奇波盒子/图鉴计数 | `SCPetInfoSync.pet_infos.pets[]`：`config_id`、`lv`、`rank`、`grade` | — | OCR 计数（优先）或逐页计数 | 计数文案待取证 |
| 1.6 | 灵子数量 | 灵子背包/图鉴计数 | `PlayerData.soulessence_infos.soulessences[]`：`id`、`lv`、`advance`、`rank`、`nums` | — | OCR 计数（优先）或逐页计数 | |
| 1.7 | 探索情况 | 「探索度」「探索等级」「探索记录」；区域名如「新芽山谷」 | `SCExplorationSync.map_info[]`：`map_id`、`lv`、`exp`、`time`、`rewards[]`；`mission_info[]`：`exploration_id`、`num`、`complete` | — | OCR：每区域探索度/等级/任务进度 | **见第 5 节：当前小程序单一百分比很可能不够** |
| 2.1 | 抽卡记录（全卡池） | 历史记录 tab：5 类 × 每页 5 行 × 翻页 | 9705 `CSGetGachaHistoryReq` → 9706 `SCGachaHistoryNtf`；`GachaHistoryItem{record_id,item[],pool_id,gacha_time}` | — | OCR（现有管线）+ 实体词典纠错 | `record_id` UI 不显示，仅协议可得 |
| 2.2 | 各卡池静态信息 | 概率说明/查看详情：提升对象、占比、概率/保底说明 | `SCGetGachaInfo` → `GachaPoolInfo{gacha_pool{pool_id,pool_draw_count,...}, pity[{pity_id,pity_count,is_completed}]}` | 官网公告/详情页（已有采集管线）；客户端 HTTP `gachapooldetail`（待验证） | 官方公告静态数据（安全）+ OCR 核对 | 竞品/我们已有 `game_20261126_pools.json` 样例 |
| 2.3 | 每池抽数 / 保底 | UI 未发现（静态文本未搜索到"已抽/抽数/保底次数"类文案，待实机确认） | 同上 `pool_draw_count`、`pity_count` | — | 由抽卡记录**推算**（每池条数、距上次五星）；精确值仅深度模式 | |
| 3.1 | 每角色装备评分 | 角色-装备页「**装备评分：83**」（静态文本已确认） | `Ornament{guid,id,lv,infos[],affixes[],score,grade,quality,wear_hero}`；`HeroItemInfo.oguid[]` | — | 每角色 OCR 一个总分（最快）；可选明细 | 「当前制作金色品质及以下的防具、饰品可提升评分」 |

**字段总量估算**：1（名片）+ 2~8（角色列表页）+ N（每角色装备页，本账号 7 / 满图鉴约 36）+ 2（奇波/灵子计数）+ 2~5（探索）+ 9+（抽卡分页）。当前账号约 **25 张截图**，满图鉴账号约 **55~65 张**；OCR 单张 0.2~0.5s，自动导航下 1~4 分钟可完成。

---

## 2. 封号风险分级（这是方案的核心决策）

| 通道 | 原理 | 服务端可见异常 | 客户端反作弊可见 | 封号风险 | 本方案定位 |
|---|---|---|---|---|---|
| **A. 屏幕只读采集** | Windows 窗口截图 / Android `MediaProjection` 系统录屏（均需玩家授权） | 无（与截图/录屏无区别） | 无 | **极低** | **两端默认** |
| **B. UI 自动点击** | Windows `SendInput` / Android 无障碍服务（官方启动器/游戏以管理员运行，普通权限工具会被 UIPI 拦截；M2 需以管理员身份运行本工具） | 无（正常输入事件） | 可能被"宏行为"分析 | 低（ToS 仍禁止脚本，但无协议证据） | 可选开关 |
| C. 公开官网/公告 | HTTPS 静态页 | 无 | 无 | 无 | 默认（卡池静态信息） |
| D. 被动抓包 | 网卡嗅探 | — | WinDivert 驱动 | 不可行：gate v3 握手密钥无法从旁路推导 | 不做 |
| **E. 握手劫持（现有 collect-gate）** | 改 `CSEnterGame` 客户端公钥，成为会话端点 | **有**：官方客户端后续帧解密失败产生无效帧；登录后机器速度查全量历史；只发 9705 无正常 RPC 流 | WinDivert 驱动 + 提权 | **中-高** | **仅 Windows"深度模式"**，显式风险提示，非默认 |
| F. 进程内存 / Frida | 读 IL2CPP 对象 | 无 | ACE 可扫描模块/句柄/线程 | 高 | 不做 |
| G. adb 外部截屏/输入采集 | PC 通过 adb 控制手机/模拟器 | 无 | 无 | 技术可行但**不符合本次产品形态** | **明确不采用**（adb 仅开发期装包/看日志） |

**结论**：要做到"不封号"，就把采集面收敛到 A + C。E 保留能力但不作为默认路径；F 不做；G 不作为实现方式。

---

## 3. 推荐架构

```
┌────────────── Windows 玩家链路 ──────────────┐   ┌────────────── Android 玩家链路 ──────────────┐
│ PC 客户端（E:\AzurePromilia）                 │   │ 手机游戏（MuMu 模拟器开发测试）                │
│        ↓ 窗口截图（DXGI/BitBlt）               │   │        ↓ MediaProjection 系统录屏（用户授权）  │
│ [lsxy_collector Windows 工具]                 │   │ [lsxy_collector Android App]                  │
└──────────────────────┬────────────────────────┘   └──────────────────────┬───────────────────────┘
                       └────── 共用契约：schema / 字典 / 布局档 / golden 语料 ──────┘
                                              │
              OCR/模板 → screen parsers → capture.json → 复核 → 小程序 import payload
                                              ↑
              [ap_pipeline 解包流水线] 字典/图标/文本锚点（随游戏版本自动重建）
```

> **两条链路的关系**：共用**数据契约**（`schema/capture.schema.json`）、**字典/布局档**与**测试语料**；解析逻辑两端各自实现（Windows 用 Python、Android 用 Dart），以同一套 golden 截图保证识别结果一致。截图来源不同——Windows 是窗口截图，Android 是 App 内系统录屏。**adb 只用于开发期给模拟器装 APK/看日志，不参与任何导入导出数据流。**

### 3.1 工具形态
- **共用资产**：`schema/capture.schema.json`、`data/dictionaries`、`data/layouts`、`tests/golden`（两端都以它们为准）。
- **Windows 核心（先做）**：Python 包 `lsxy_capture`（模型、OCR、屏幕解析器、字典、normalize、复核逻辑）+ CLI + 本地 Web 审阅/导入页（FastAPI；复用 `lsxy_relay` 经验）。
- **Windows 客户端（Phase 2）**：PySide6 桌面壳（窗口选择、透明引导层"下一步点这里"、托盘常驻）+ PyInstaller 单文件 exe。
- **Android 链路（第二步）**：Flutter App（复用你现有 Flutter/OCR 链路），`MediaProjection` 录屏 + 本地 OCR（ML Kit 中文 或 ONNX），Dart 侧按同一份 schema/布局档实现解析，采集结果在 App 内复核、导出 JSON/分享；在 MuMu 模拟器上开发测试，真机同样可用。
- **iOS**：不单独开发；提供 Web 导入页（手机相册多选截图 → 识别 → 导出/分享给小程序）。

### 3.2 采集模式（三档，默认第一档）
| 模式 | 行为 | 风险 | 适用 |
|---|---|---|---|
| M1 手动导航 + 自动识别 | 工具提示"请打开 XX 页"，玩家操作，工具识别屏幕 | ≈0 | 默认 |
| M2 自动导航 | 工具用 OCR 定位按钮并点击/滑动（Windows SendInput / Android 无障碍；含节流、随机间隔） | 低（宏） | 用户显式开启 |
| M3 深度模式 | 复用 collect-gate 协议客户端，拿精确 record_id/pity（**仅 Windows**） | 中-高 | 用户显式确认，单独文档与免责声明 |

---

## 4. 采集流程（玩家视角，M1/M2 通用）

### 4.1 Windows 玩家（PC 客户端）
1. 启动工具 → 选择游戏窗口 → 自动识别游戏版本。
2. **名片/个人信息**：识别 UID、昵称、创号日期。
3. **角色列表**：逐页识别全部角色（名字、星级、等级），映射 bid；数量=去重计数。
4. **角色装备页**：逐个角色打开「装备」tab，识别武器/防具 `+N`；装备详情页（品质/主属性/套装）作为后续可选。
5. **奇波/灵子**：识别图鉴或背包的拥有计数（优先读计数，读不到再逐页数）。
6. **探索**：识别探索等级、各区域探索度/探索记录进度。
7. **抽卡历史**：5 类 tab × 逐页识别（复用现有 OCR + 名称词典纠错）。
8. **复核页**：逐字段显示来源截图与置信度，低置信标黄，人工确认后导出。
9. 输出：`capture.json` + 小程序 import payload；可选本机备份与历史版本对比。

### 4.2 Android 玩家（App，MuMu 开发测试）
1. App 引导页 → 玩家点「开始采集」→ 系统弹出录屏授权（MediaProjection）→ 允许。
2. App 悬浮条提示当前步骤；玩家按提示打开名片/角色/装备/探索/抽卡页。
3. App 按提示截取当前屏幕并本地识别（也可开 M2 自动翻页），逐字段累积结果。
4. App 内复核表：低置信标黄，可重拍/手改。
5. 导出：生成同一份 `capture.json`；通过分享/剪贴板/二维码交给小程序导入页。
6. 全程不读取游戏进程、不修改任何输入以外的东西；M2 自动点击为可选开关。

### 4.3 iOS 玩家
1. 用系统截图逐页截图（相册）。
2. 打开 Web 导入页 → 多选上传 → 识别 → 复核 → 复制 JSON/分享给小程序。

---

## 5. 小程序侧契约改动（`D:\xingyuan-gongfang`）

现状（已确认）：`normalizePlayerProfilePayload` 支持
`uid / nickname / avatarBid / explorationProgress / ownedCharacterBids / ownedChiboIds / ownedSoulIds / soulBuildsById / buildsByCharacterBid / gachaRecords`。

需要新增/调整：

1. **入坑时间**：`playerCreatedAt`（ISO 日期）或 `playerPlayDays`；导入时写入 `profile.startDate` / `profile.playDays`（store 已有字段，import 目前不写）。
2. **装备评分**：`buildsByCharacterBid[id].equipScore`（整数）；同步扩展 `normalizeBuild` 白名单与 `server/profile-cas.cjs` 的 `BUILD_FIELDS`；角色明细页展示。
3. **探索模型（已确认：分区 + 全局聚合）**：
   - 新增 `explorations: [{ mapId, name, percent, level, missionsDone, missionsTotal }]`（协议 `map_info` 按 `map_id` 下发，静态文本有「新芽山谷-探索完成」「再解锁1个探索记录」等区域/记录文案）；
   - 同时保留 `explorationProgress` 作为全局聚合（排行榜兼容）；
   - M0 实机确认游戏内「探索度」的展示口径后，补全区域名与百分比来源。
4. **计数兜底**：若只 OCR 到数量、没识别到完整列表，payload 增加 `ownedCharacterCount/ownedChiboCount/ownedSoulCount`（缺失数组时只更新计数，不清空列表）。
5. 测试：`tests/playerProfileImport.test.js`、`tests/profileCas.test.js`、页面快照与云端 CAS 拒绝未知字段的用例同步扩展。

---

## 6. 游戏更新后的维护

| 变更类型 | 影响 | 自动/人工 | 机制 |
|---|---|---|---|
| 资源/版本更新 | 角色/奇波/灵子/物品增删、图标变化 | 自动 | `ap_pipeline.py check/run`：manifest 版本变化 → 重跑 lua/proto/icons；`sync_dictionaries` 生成 `data/dictionaries/*.json` |
| UI 文案/布局变化 | 锚点失效、字段位置移动 | 半自动 | 文本锚点（`static_text_keys.json`）+ OCR 定位；`data/layouts/<appVersion>.json` 版本化；校准向导一键框选 |
| 新增字段/页面 | 解析器缺失 | 人工 | screen parser 插件化，新增一个 `screens/xxx.py` 即可 |
| 协议变化（深度模式） | proto/opcode/weak 表变化 | 自动 proto + 人工 crypto | proto 从 `.r` 的 FileDescriptorSet 自动重生成；weak 表/握手 label 变更需人工逆向（成本高）→ 再次说明 UI 优先 |
| 分辨率/窗口模式变化 | 坐标漂移 | 自动 | 只用"文本锚点相对定位"，不依赖绝对坐标；`data/layouts` 按平台（Windows 窗口尺寸 / Android 机型分辨率）分别版本化，模板按缩放自适应 |

回归：每个版本录一套截图进 `tests/golden/<version>/`，CI 断言 OCR 结果；发版前跑一次"自检页"。

---

## 7. 平台可行性

| 平台 | 截图来源 | 导航 | 结论 |
|---|---|---|---|
| **Windows 玩家** | 本机 PC 客户端窗口（DXGI Desktop Duplication / BitBlt） | `SendInput`（可选）/ 手动 | ✅ 主链路，先做；PC 上开发测试 |
| **Android 玩家** | App 内 `MediaProjection` 系统录屏（用户授权，无需 root） | 无障碍服务（可选）/ 手动 | ✅ 第二链路；**在 MuMu 模拟器上开发测试**，真机同构 |
| **iOS 玩家** | 系统相册截图（手动） | 无 | ⚠️ 仅 Web 导入页批量识别，不做自动导航 |
| **（不采用）adb 外部采集** | `adb screencap` / `adb input` | — | ❌ 不作为导入导出实现；adb 仅开发期装包/看日志 |

---

## 8. 目录结构（本目录）

```
D:\蓝色星原\lsxy_collector\
  README.md
  docs\PLAN.md                 # 本文
  docs\FIELD-MATRIX.md         # 字段矩阵（实施时随 UI 取证更新）
  docs\BAN-RISK.md             # 风险分级与红线（对外说明用）
  docs\UI-MAP.md               # 各界面截图/锚点/预期文本（M0 产出）
  schema\capture.schema.json   # canonical capture.json（两端共用）
  src\lsxy_collector\          # 两端共用核心（Python）
    model.py                   # 数据模型/校验
    ocr.py                     # RapidOCR 封装 + 词典纠错
    templates.py               # 图标/锚点匹配
    screens\                   # 各界面解析器
    normalize.py               # → 小程序 import payload
  apps\windows\                # Windows 工具：窗口截图、SendInput（可选）、复核 UI
  apps\android\                # Android App（Flutter）：MediaProjection、本机 OCR、复核/导出
  apps\web_import\             # iOS/通用 Web 导入页（上传截图 → 识别 → 导出）
  tools\sync_dictionaries.py   # 从解包产物同步字典（两端共用）
  data\dictionaries\           # 角色/奇波/灵子/物品/文本锚点
  data\layouts\                # 版本化布局档（Windows/Android 各一套分辨率）
  tests\golden\                # 版本回归截图
  legacy\                      # 迁入的历史探索代码（见第 10 节）
```

---

## 9. 里程碑（确认后执行）

| 阶段 | 内容 | 产出 | 预估 |
|---|---|---|---|
| M0 | **UI 取证（先 Windows/PC）**：录屏/截图定位「创号日期 / 装备评分 / 探索度 / 奇波·灵子计数」四个页面，产出 UI-MAP | 截图 + 锚点表 + 字段确认 | 0.5~1 天 |
| M1 | 共用核心：模型、OCR、词典、normalize、6 个 screen parser | CLI 可跑通单个账号全量 | 3~4 天 |
| M2 | Windows 工具：窗口截图 + 复核 Web UI + 导出 | Windows 玩家可用 | 2~3 天 |
| M3 | 小程序契约扩展（入坑时间/装备评分/探索区域）+ 测试 | 跨仓库改动 + 导入页联调 | 2~3 天 |
| M4 | **Android App（Flutter + MediaProjection + 本机 OCR）**，MuMu 开发测试 | Android 玩家可用 | 5~7 天 |
| M5 | 更新适配 + 字典同步 + golden 回归 + 打包 | Windows exe / Android APK | 2~3 天 |
| M6（可选） | 深度模式整合（collect-gate，仅 Windows）+ 风险告知 | 高级选项 | 1~2 天 |

M0 完成后会先给你一版"实际截图 + 字段对照"，再进入 M1；M4 的模拟器只用于开发测试 Android App 本身，不承担数据采集。

---

## 10. 代码迁移（已执行，2026-11-28）

新根：`D:\蓝色星原\lsxy_collector`。迁移已完成，旧路径用 **目录联接（junction）** 保持兼容：

- `D:\蓝色星原\lsxy_gacha_tool` → `legacy\gacha-tool`；原路径 junction，`collect-gate.cmd` 等快捷方式仍可用
- `D:\蓝色星原\competitor` → `legacy\competitor`；原路径 junction
- `D:\ap_work` 中与采集相关脚本（`capture*.ps1`、`android_adb.py`、`ocr_import.py`、`profile_dump.py`、`build_import_payload.py`）→ 复制为 `legacy\ap-work-capture\`（原目录不动，避免破坏解包流水线；`android_adb.py` 仅作历史参考，不作为 Android 链路实现）
- 大数据（`E:\ap_extract`、`D:\ap_work\proto_dump`）**不移动**，通过 `config.json` 引用；`sync_dictionaries.py` 只读复制所需 JSON。

---

## 11. 已确认决策与剩余待定

**已确认（2026-11-28 你的答复 + 更正）**

1. **双端产品形态**：Windows 链路（PC 客户端 + 桌面工具）与 Android 链路（手机 App）**并行开发**；Windows 在 PC 上开发测试，Android 在 MuMu 模拟器上开发测试。
2. **adb 不作为导入/导出实现**；仅开发期用于装 APK/看日志。
3. **采集模式**：默认"只读 + 手动导航"（M1），自动点击（M2）作为可选项。
4. **探索模型**：按区域采集 + 全局聚合入库。
5. **小程序契约扩展**：本轮一起做（跨仓库分支 + CAS + 测试）。
6. **M0 实机取证**：先用 PC 客户端（`E:\AzurePromilia`）；Android 流程在 M4 用 MuMu 验证。

**剩余待定（不阻塞 M0/M1，可用默认值先跑）**

1. **装备评分粒度**：游戏 UI 没有官方评分；v1 用武器/防具 `+N` 算 0~100 自制养成度（`docs/EQUIPMENT-SCORE.md`），每件装备明细作为 v2。
2. **入坑时间口径**：默认取「创号日期」（`PlayerBasicInfo.regtm` 同源）；若 UI 不可见则允许手填一次并标注来源。
3. **Android App 技术栈**：建议 Flutter（复用你现有 Flutter 链路）；若你更倾向原生 Kotlin 可在 M4 前改。
4. **iOS**：本轮不开发，只提供 Web 导入页兜底。

---

## 12. 证据索引

- UI 文本：`E:\ap_extract\wiki_site\static_text_keys.json`（`创号日期`、`装备评分：83`、`探索度`、`探索等级`、`探索记录`、`新芽山谷-探索完成` 等）
- 角色页截图：`D:\ap_work\out\android\roster_00.png`（角色列表 + 详情 + 底栏「装备」tab + 左下 UID）
- 抽卡页截图：`D:\ap_work\out\details1.png`、`D:\ap_work\out\android\gacha_history_01.png`
- 协议：`D:\ap_work\proto_dump\out\{CSCore,Core,CommonMsg,Pet,WorldMap,Gacha}.proto.txt`
- 现有能力：`D:\蓝色星原\lsxy_gacha_tool\lsxy_gacha\{ocr_import,profile_dump,gacha_proto}.py`；解包流水线 `D:\ap_work\pipeline\ap_pipeline.py`
- 竞品对照：`D:\蓝色星原\competitor`（其默认走协议劫持；本方案刻意不走）

---

## 13. 实施进度（2026-11-28）

**已完成（M1 核心，不依赖实机页面）**

| 项 | 状态 | 证据 |
|---|---|---|
| 数据模型 / capture.json 规范 | ✅ | `src/lsxy_capture/model.py`、`schema/capture.schema.json` |
| 实体词典（角色/奇波/灵子/装备 + UI 锚点） | ✅ | `data/dictionaries/*.json`：24 / 154 / 75 / 143 / 2683 条 |
| OCR 封装与文本框工具 | ✅ | `src/lsxy_capture/ocr.py`（RapidOCR） |
| 抽卡历史解析 + 名称纠错 + 分页去重 | ✅ | `screens/gacha.py`；PC 实机 5 行 + 三页 fixture 15 条；`禁呢→禁呪`、`夜鸡图腾→夜鸮图腾` |
| 卡池汇总（抽数/五星数/保底计数） | ✅ | `pools.py`；payload 输出 `gachaPools` |
| 卡池静态信息（概率/UP/档期） | ✅ | `data/pools.json`（`tools/sync_pools.py` 从官方公告/观测详情生成）；并入 `gachaPools.rates/featured/startAt/endAt` |
| M0 实机取证 | ✅ | `docs/M0-RESULTS.md`；截图 `out/screens/m0_*.png` |
| 探索分区解析（实机校准） | ✅ | `m0_explore_panel.png` → 雾叶密林 0%、倚风林地 0%、狼嚎平原 1%、LV.0、平均 0.3% |
| 灵子/背包数量解析（实机校准） | ✅ | `m0_bag_souls.png` → `库存37/5000`；`parse_counts(kind="souls")` → 37 |
| 装备强化等级解析（替代评分） | ✅ | `m0_equip_try1.png` → weapon/armor `+0/+0`；写入 `builds[].weapon/armor` |
| 名片/装备/探索/背包解析器 | ✅ | `screens/{profile,equipment,exploration,bag}.py` |
| 会话合并（整页去重、角色 upsert） | ✅ | `session.py` |
| Windows 窗口枚举/截图 + 单屏解析 CLI | ✅ | `capture_win.py`、`cli.py capture-win/parse-image` |
| 提权采集代理（启动器/截图/按键） | ✅ | `tools/elev_agent.py`；实测启动游戏并登录（游戏内点击/按键可注入，按键需完整 40 字节 `INPUT` 结构） |
| 小程序契约：入坑日期 + 装备评分 | ✅ | `playerProfileImport.js`、`stores/build.js`、`roster.vue`、`profile-cas.cjs` |
| 小程序：探索区域 + 拥有数量（本地 extras） | ✅ | `src/stores/playerExtra.js` + 导入/展示；不改 userSync/CAS |
| Web 人工兜底（创号日期/评分复核/数量） | ✅ | 页面可手填日期、逐角色评分、角色/奇波/灵子数量 |
| 历史代码迁移 | ✅ | `legacy/{gacha-tool,competitor,ap-work-capture}`；旧路径 junction |
| Android App 玩家资料采集（Flutter） | ✅ 首版 | `D:/lsxy_gacha_app`；35 项 Flutter 测试通过；背包库存按页签归属 |
| Android 装备强化 + 逐图角色手选 + 角色数量 | ✅ | `player_parser.dart` / `player_screen.dart`：`+N` 解析、空槽补 0、识别不到角色时从词典手选、强化复核可改 |
| PC 智能识别（自动分流） | ✅ | `screens/detect.py` + `/api/auto-parse`；一次多选截图自动判断名片/装备/探索/背包/抽卡 |
| PC 装备页角色指定 | ✅ | 复核表对未识别角色提供词典下拉；武器/防具 `+N` 可手改 |
| 自制装备评分 v1 | ✅ | `normalize.py` / `player_document.dart` 的 `enhancement_score`；0~100，见 `docs/EQUIPMENT-SCORE.md` |
| Android 应用内截屏 | ✅ | `MainActivity.kt` + `CaptureService.kt` + `screen_capture_service.dart`：MediaProjection 授权→5 秒倒计时→前台服务截帧→OCR；MuMu Android 12 已验证 |
| Android 手动 UID / 清空 | ✅ | 玩家资料页顶部可手填 UID；右上角清空本次采集；识别失败不再卡住导出 |
| 玩家资料上传 / 取件码 | ✅ | relay 新增 `/v1/player-sessions`（创建/claim/consume）；PC `/api/relay/upload-player` + Web 上传卡片；Android 导出弹窗「上传取件码」 |
| 小程序玩家资料取件码导入 | ✅ | `src/utils/playerRelay.js` + 导入页取件码卡片；确认导入后 consume，失败保留 15 分钟过期 |
| 对接标准 | ✅ | `docs/PLAYER-UPLOAD-STANDARD.md`：`lsxy-player/v1` schema、API、错误码、小程序流程、版本规则 |
| Web 导入页（Windows 直采 + 手机上传） | ✅ | `apps/web_import`：`/api/windows`、`/api/capture`、`/api/parse`、`/api/auto-parse`、`/api/payload`、`/api/relay/upload-player` |
| 测试（采集器） | ✅ 52 passed + 1 skipped | `python -m pytest -q` |
| 测试（小程序） | ✅ 190 文件 / 3234 passed / 6 skipped | `npx vitest run`；改源码后需 `npm run build:mp-weixin` |
| 测试（Android App） | ✅ 35 passed | `flutter test` / `flutter analyze` |
| `dist/lsxy-collector.exe` | 173,778,681 B | `d66573cfea19192479a0d6ba…` |
| `D:/lsxy_gacha_app/build/app/outputs/flutter-apk/app-release.apk` | 93,907,001 B | `b0b5a5a5b205afb5c0ecf17a…` |

**M0 实机结论（2026-11-28）**

- 探索：游戏按**子区域**给 `探索度N%` + 区域等级 `LV.N` + 收集计数，单一全局百分比是简化；采集器已按区域解析，全局值取平均（0.3%）并标注估算。
- 灵子：`库存37/5000` → 37；背包解析器按页签归属。
- 装备：UI **没有装备评分**，只有属性与强化 `+N`；按你的决定改用强化等级。忒拉拉装备 2 件（`+0/+0`），其余 6 名 5 槽全空，武器/防具统一记 `+0/+0`；解析器用「一键装备」锚点区分空槽与未采集。
- 创号日期：当前进度未解锁入口（头像/成就/设置/用户中心/任务/活动均无），先留空/手填。
- 奇波：奇波小屋 01 有 4 只、02 为空；`7/30` 是好感不是总数；图鉴入口未找到，4 只均为不同种类，按已拥有种类数口径记 4（待图鉴复核）。
- 抽卡：PC 历史页 5 行与 Android 版式一致，解析器已验证。

**本轮双端测试（2026-11-28）**

- PC（冻结版 exe）：4 张实机截图走 `/api/auto-parse`，名片/装备/探索/背包/抽卡分流 4/4 正确；装备页未识别角色会进入复核表，可用词典下拉指定；`weapon=80, armor=90` → `equipScore=100`；headless Edge 加载页面无脚本错误；采集器 49 passed。
- Android（MuMu Android 12，APK 实装）：相册选 2 张装备页 → 逐图角色手选（璐璐卡/忒拉拉）→ 复核表显示 `0/0` → 手改 `80/90`；手填 UID 后导出 JSON；MediaProjection 授权→5 秒截帧→OCR 链路通过（首次截取名片页成功写入 UID）；`flutter test` 34 passed、`flutter analyze` 0 issue。
- 测试中发现并修复：手填 UID 后摘要不刷新（补 `setState`）；首页副标题仍写“装备评分”；截到 App 自身时把“昵称（1 张）”误当昵称（加过滤）；新增右上角“清空本次采集”；MediaProjection token 改为一次性，下次重新授权。
- 未覆盖：用 MediaProjection 截“相册里带黑边的截图”再走装备解析（非真实游戏全屏场景）未稳定复现；需在真机/模拟器直接截游戏画面复验。
- 上传链路：本机 relay 实测 PC `/api/relay/upload-player` → 取件码 → claim（7 角色 / 3 探索区域，抽卡字段被丢弃）→ consume 后再次 claim 410；Android 实装 `adb reverse` 后从导出弹窗上传 → PC claim（UID 正确）→ consume 410；小程序 `playerRelay` 3 项单测通过。

**剩余项（均有人工兜底，不阻塞使用）**

1. 创号日期：等页面解锁，或手填。
2. 奇波图鉴已拥有种类数：找到入口后补自动解析；当前按奇波小屋 4 只（均为不同种类）记 4，待图鉴复核。
3. 装备评分：如后续需要精确值，可选用协议深度模式读 `Ornament.score`（有风险，不默认）。
4. 角色列表整页枚举 / 自动逐页遍历（当前需逐个角色打开装备页；提权代理已能点击/按键，可编排）。
5. Android 14+ 真机验证 MediaProjection 前台服务/通知权限（模拟器 Android 12 已通过）。
6. 可选：extras 云同步。
7. 上传中转部署：需要 HTTPS 域名/证书，部署 `lsxy_relay`；小程序公众平台加 request 合法域名，`src/config/env.js` 填 `relayBaseUrl`。
8. 取件码目前是 bearer secret；需要“仅本人”时再加 `wx.login`/云函数代理绑定。

**产物校验**

| 产物 | 大小 | SHA-256 前缀 |
|---|---|---|
| `dist/lsxy-collector.exe` | 173,778,681 B | `d66573cfea19192479a0d6ba…` |
| `D:/lsxy_gacha_app/build/app/outputs/flutter-apk/app-release.apk` | 93,907,001 B | `b0b5a5a5b205afb5c0ecf17a…` |

---

## 14. v0.8.0 进展（2026-11-29）

- **自动翻阅实机跑通**：角色+装备 8/8、灵子 21 种（库存 37）、奇波 4 只（含 1 只新图鉴缺 ID）、
  抽卡历史 5 卡池 11 页/42 条；客户区坐标、OCR 锚点、滚动/切屋、安全区、管理员检测已落地。
  报告见 `docs/AUTO-RUN-REPORT.md`。
- **PC 界面重组**：概览 / 采集 / 我的数据 / 导出；新增数据健康与待编辑清单、结构化编辑对话框、
  导出范围开关、高级 JSON 编辑/校验、主题与空状态。
- **契约修复**：抽卡补 `batchId/batchIndex/batchSize/dedupeKey/entryType`；玩家 JSON 带
  `schemaVersion/kind` 信封；中转只回传实际提供的域（不再补空数组）并透传 `explorationProgress`。
- **Android / 小程序**：暂停，不再产出 APK；PC 导出改为本地 JSON，不包含小程序码/取件码/中转。
- **多分辨率/窗口**：PC 界面 1080×680 / 1280×820 / 1920×1080 已渲染检查；游戏 1600×900 窗口化已校准，
  1920×1080 窗口与 2560×1440 全屏可截图/点击，但 HUD 锚点会漂移，非 1600×900 会提示先 overlay 校准。
- **产物**：Windows 0.8.0 onedir/onefile（本地 `dist/release/`，未发布 Release）。
- **仍缺**：满图鉴角色多页压测、更新后新增图鉴的自动词典同步、1920/2560 各模式的分辨率布局档。

---

## 15. v0.8.1 窗口化采集（2026-11-29）

- 采集页新增「窗口化采集（固定 1600×900）」复选框，默认勾选并持久化；设置对话框同步显示。
- 勾选时：游戏未运行则写入 Unity 显示配置；游戏已运行且为窗口模式则直接把客户区调整为 1600×900（需管理员）；全屏时提示先切「窗口」。取消勾选不改任何配置或窗口尺寸。
- 刷新窗口/开始采集前会重新应用，避免游戏启动后仍是旧尺寸；调整后会刷新窗口列表，防止用旧客户区坐标截图。
- 角色技能等级正则兼容低分辨率 OCR 的 `Lv:1` / `Lv,1` / `Lv：1`；五档原生分辨率（1280×720 / 1366×768 / 1600×900 / 1920×1080 / 2560×1440）名称/等级/5 技能/六维全部识别正确，详见 `docs/AUTO-RUN-REPORT.md`。
- **产物**：Windows 0.8.1 单文件 `dist/release/lsxy-gacha-export-0.8.1-win-x64.exe`（本地，未发布 Release）；全量 105 passed / 1 skipped，exe `--self-test` 通过。

---

## 16. v0.8.2 一键全自动（2026-11-29）

- 采集方式新增首项 **「全自动（名片/角色/灵子/奇波/抽卡/探索）」**：从游戏内主界面开始，程序自己退回主界面、开菜单、切角色/背包灵子/奇波/观测历史/冒险地图，跑完四类自动翻阅和探索采集；创号日期不采集，健康检查也不再提示。
- 导航全部走 OCR 文本锚点 + 校准坐标兜底；不点抽卡、购买、分解、放生、整理。任一段失败记警告并继续下一段，结束尽量回主界面并生成 `manifest_all_*.json`。
- 修复自动翻阅的两个效率问题：角色左栏未滚动时不再重复扫第二页；灵子/奇波连续点空时提前结束当前页。
- 实机结果：名片、角色 8/8、灵子 15 种（库存 37）、奇波 7 只、抽卡 5 池 14 页、探索度全部成功，最终 `manifest_all` 无警告；菜单「背包」OCR 偶发读不到时用校准坐标兜底。
- 创号日期从 UI、健康检查与导出中移除（旧数据字段仅保留兼容），全自动不采集也不提示。
- **产物**：Windows 0.8.2 单文件（本地 `dist/release/`，未发布 Release）。

---

## 17. v0.9.0 初始化 → 自动采集 → 单项重采 → 导出预览/维护（2026-11-29）

- 新增 `game_session.py`：初始化截图并识别登录页/加载中/游戏内/菜单/子页；登录页自动点击「开始旅程」，处理游戏前警告、更新提示、每日礼赠浮层。初始化不自动启动启动器。
- 采集页改为「1 初始化连接 / 2 自动采集 / 3 使用说明」；移除顶栏重复「自动采集」按钮和采集方式下拉，6 个采集项带复选框、状态与「重采」；手动截图/监听收进高级区。
- `SequenceRunner` 支持 `run_all(sections)`、`run_section(section)`、`FeatureLocked`/`lockedSections`；未解锁域跳过并提示，不阻塞其他域；角色不再重复 emit。
- `CaptureState` 增加 `section_snapshot/clear_section/restore_section`，单项重采先快照、成功替换、停止/失败恢复。
- 导出页新增「结果预览 / 结果维护」tab 和「导出」菜单；维护支持删除单条、编辑玩家/角色/探索、添加词典条目、清空某域、恢复自动生成，改动写入 `payload_override`。
- 新增 `HelpDialog` 完整使用说明，采集页提供步骤卡；版本 0.9.0。
- 产物：Windows 单文件 `dist/release/lsxy-gacha-export-0.9.0-win-x64.exe`（166 MB，文件版本 0.9.0）；`--self-test` 退出码 0、`ok: true`，exe 窗口冒烟通过。全量 125 passed / 1 skipped。
- 清理：删除遗留 `AutoDialog`/`MODES`；`--self-test` 与手机上传页不再显示创号日期；采集页主操作按钮上移，矮窗口无需先滚动。

## 18. v0.9.1 只采集已装备的装备（2026-11-29）

- 装备页空槽不再写成 `+0`：只有 OCR 到真实 `+N`（含 `+0`，代表已装备未强化）才记录 `weapon/armor`；空槽保持 `null`。
- 自动采集时，若某角色武器和防具都没有已装备项，不写入装备条目、不再触发“缺强化等级”提示；角色详情仍正常采集。
- 装备 tab 点击后不再重复等一次整页 OCR，直接由装备页抓图校验「一键装备」，减少逐角色耗时。
- 全量测试更新；构建 `dist/release/lsxy-gacha-export-0.9.1-win-x64.exe`。
