# 蓝色星原抽卡记录导出小工具

《蓝色星原：旅谣》玩家自制的 **本地截图识别 + 小程序导入 JSON** 工具（非官方）。

- Windows 桌面客户端（PySide6）+ Android App（Flutter / ML Kit）
- 只读屏幕截图，本地 OCR；**不注入、不读内存、不连接游戏协议**
- 生成「星原工坊」小程序可导入的玩家资料 / 抽卡记录 JSON
- 可选上传到自建 HTTPS 中转，拿 12 位取件码在小程序取件
- 源码以 MIT 许可证开源

> 安全边界：工具不修改游戏、不伪造登录、不抓包。默认「屏幕监听」只截取窗口；
> 「自动翻阅」会用普通鼠标点击游戏 UI（不读内存/不注入协议），可能违反游戏用户协议，请自行评估。
> 唯一的上传发生在你主动点「上传并生成取件码」时，内容只有识别出的 JSON（不含截图）。

## 下载

- [GitHub Releases](https://github.com/893312230/lsxy-gacha-export-tool/releases/latest)
  - Windows：单文件 `lsxy-gacha-export-0.6.0-win-x64.exe`
  - Android：`lsxy-gacha-export-1.1.0-android.apk`（角色详情 / 灵子 / 奇波采集）
- Windows 首次启动约 2~4 秒（单文件版需要解包）；Android 当前为内测签名。

## 界面预览

![概览](docs/screenshots/overview.png)
![角色 / 奇波 / 灵子名录](docs/screenshots/roster.png)
![导出](docs/screenshots/export.png)

## 功能

- **自动采集**：点一次「自动采集 → 屏幕监听」，之后正常翻游戏页面即可，工具自动截图识别；角色/灵子/奇波列表还可自动翻阅
- 智能识别：一次拖入多张截图，自动判断名片 / 装备 / 角色详情 / 数量 / 灵子 / 奇波 / 探索 / 抽卡并分流解析
- 名片：UID、昵称（主界面 HUD 无标签昵称也能识别）、创号日期，可手动修正
- 装备：逐角色记录武器/防具 `+N`，生成 0~100 的自制养成评分
- 角色详情：等级与 5 个战斗技能等级（Lv.N / Max），补进小程序的养成记录
- 名录：角色 / 奇波 / 灵子三个拥有列表；支持词典搜索手动补录、勾选「名录完整」后才覆盖小程序数据
- 灵子 / 奇波：识别背包右侧当前选中项的名称、等级（灵子另有进阶）
- 数量：角色 / 奇波 / 灵子拥有数
- 探索：全局百分比 + 子区域明细
- 抽卡：卡池/名称/星级/时间/批次，整页去重与人工校对
- 导出：JSON 预览、复制/保存、中转取件码、小程序码；名录未收齐时自动跳过对应数据域
- 刷新：概览页「重新识别全部」按已加载截图重建结果；名录页可随时补录/清除
- Windows 直采/自动采集：屏幕监听自动截图；角色/灵子/奇波列表可自动点击翻阅
- 手机上传（可选）：局域网内用手机浏览器上传截图到电脑识别，显示二维码
- OCR 引擎：默认 PP-OCRv6 small（与 OK-WW 同款），可回退 RapidOCR；支持区域裁剪、繁转简

## 快速开始（源码运行）

```bat
cd D:\蓝色星原\lsxy_collector
python -m pip install -r requirements.txt
python -m pip install -e . --no-deps
python apps\desktop\main.py
```

首次启动会加载 OCR 模型（约 0.3~1 秒）。识别结果会自动保存草稿，
下次启动可恢复。

### 手机上传

菜单「采集 → 手机上传…」会在局域网启动临时服务并显示二维码；
手机与电脑需在同一 Wi-Fi。关闭弹窗即停止服务。

## 打包

```bat
python -m PyInstaller --noconfirm --clean lsxy_collector.spec
:: onedir: dist\蓝色星原抽卡记录导出小工具\
set LSXY_ONEFILE=1
python -m PyInstaller --noconfirm --clean lsxy_collector.spec
:: 单文件便携版
```

- 主推 onedir：启动快，也便于按 LGPL 替换 Qt 动态库。
- 单文件版会自带解包，启动稍慢。
- 图标/版本信息在 `assets/`；小程序码在 `assets/miniprogram-code.png`。

## OCR 与语料回归

```bat
python -I -m pytest -q
python tools\ocr_bench.py                 :: 默认 PP-OCRv6 + 区域裁剪
python tools\ocr_bench.py --engine rapidocr --no-crops
set LSXY_RUN_OCR=1
python -I -m pytest tests\test_integration_ocr.py -q
```

环境变量：

| 变量 | 说明 |
|---|---|
| `LSXY_OCR_ENGINE` | `onnxocr`（默认）/ `rapidocr` |
| `LSXY_OCR_CROPS` | `0` 关闭区域裁剪 |
| `LSXY_OCR_TEXT_SCORE` | 识别置信度阈值，默认 0.3 |
| `LSXY_HOME` | 截图/缓存目录（默认 `~/.lsxy_collector`） |

## 小程序码

个人主体小程序不能用普通二维码/URL Link 直接打开，必须使用官方「小程序码」。
请从微信公众平台下载指向 `pages/import/import` 的小程序码，放到：

- PC：`assets/miniprogram-code.png`（打包后随程序分发）
- Android：`assets/miniprogram_code.png`

缺失时程序会显示占位说明，不会伪造二维码。

## 目录

```
apps/desktop/            桌面客户端入口（PySide6）
src/lsxy_capture/        采集核心：模型 / OCR / 解析 / 归一化
  ui/                    客户端界面、状态、工作线程、对话框
  screens/               名片/装备/角色详情/数量/灵子/奇波/探索/抽卡解析器
  service.py             GUI 与手机上传共用的服务层
  layout.py              按界面裁剪 OCR 区域
  ocr_engines.py         PP-OCRv6 / RapidOCR 适配层
schema/                  采集结果 schema（两端共用）
data/                    角色/灵子/装备词典与卡池静态数据
tests/                   单元测试、真实截图语料回归
docs/                    方案、M0 取证、界面地图、上传标准
```

数据契约（不要改名）：`lsxy-capture/1`、`lsxy-player/v1`、`lsxy-gacha/v1`。

## 测试

- 桌面核心：`python -I -m pytest -q`（含 OCR 语料、昵称、卡池容错、GUI 状态）
- GUI：`pytest tests/test_ui_gui.py`（offscreen）
- Android：`flutter test` / `flutter analyze` / `flutter build apk --release`
- 中转：`python -m pytest -q`（`lsxy_relay`）
- 小程序：`npm test` / `npm run build:mp-weixin` / `npm run check:package`

## 开源与许可

- 本项目：MIT（见 `LICENSE`）
- 第三方组件与模型许可见 `THIRD_PARTY_NOTICES.md`
- 游戏素材版权归蛮啾网络与《蓝色星原：旅谣》各权利方；本项目不包含游戏客户端文件

## 已知限制

- 创号日期入口在当前游戏版本未解锁，需手填或留空
- 装备页不显示角色名，识别后需在复核表里选择角色
- 奇波小屋一次只展示一只选中奇波；要收齐名录需逐只截图或在「名录」页手动补录
- 灵子背包的「库存」是份数（含重复），去重后的种类数以「名录」页勾选为准
- 官方小程序码需要你自行从微信公众平台下载并放入 `assets/`
- 协议深度模式（`legacy/collect-gate`）仅作历史研究，不随客户端分发
