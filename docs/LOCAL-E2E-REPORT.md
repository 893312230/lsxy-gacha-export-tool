# 本地链路功能测试报告（2026-11-28）

## 环境

- PC：Windows，`dist/lsxy-collector.exe`（冻结版）+ 本地 FastAPI 8765
- 中转：生产 `https://relay.xgbd.com.cn`（Nginx + Docker `lsxy-relay`）
- 小程序：`D:/xingyuan-gongfang`，微信开发者工具（已登录 Staunch。）
- Android：Flutter `D:/lsxy_gacha_app`；模拟器链路此前已用本机 relay 验证

## 1. 中转服务

```bash
cd D:/蓝色星原/lsxy_relay && python -m pytest -q
# 17 passed
```

覆盖：创建/领取/消费、过期、限流、超大 payload、重复 id、抽卡/玩家类型隔离、加密、无明文码、可选上传 Token。

## 2. PC 采集端

```bash
cd D:/蓝色星原/lsxy_collector && python -m pytest -q
# 52 passed, 1 skipped
```

冻结版 exe 实测：

1. 启动 `dist/lsxy-collector.exe` → `http://127.0.0.1:8765/`
2. `POST /api/relay/upload-player`，baseUrl=`https://relay.xgbd.com.cn`，带生产 Upload Token
3. 返回 `{"code":"2WVD-C10V-W5KY","kind":"player","characterCount":7}`
4. claim 返回 UID `10000000001`、7 个 build、3 个探索区域
5. consume 后再 claim → 410

安全：

- 空 Token / 错误 Token → 上传被拒绝（HTTP 400，`上传令牌无效`）
- 抽卡字段不会进入玩家资料 payload（中转清洗）

## 3. 小程序

单测：

```bash
cd D:/xingyuan-gongfang
npx vitest run tests/playerRelay.test.js tests/gachaRelay.test.js
# 8 passed
npx vitest run tests/profile-payload-import.test.js tests/entryNavigation.test.js
# 27 passed
```

真实中转联调（新增可选集成测试 `tests/relayLive.integration.test.js`）：

```bash
E2E_PICKUP_CODE=XXXX-XXXX-XXXX npx vitest run tests/relayLive.integration.test.js
# 1 passed
```

验证内容：
- `claimPlayerPickup` 请求 `/v1/player-sessions/claim`
- payload 满足 `lsxy-player/v1` / `playerProfile`
- `normalizePlayerProfilePayload` 得到 UID、7 个 build、3 个探索区域
- consume 后再次 claim → 410

微信开发者工具：
- `check_wechatide_status`：已登录，无过期
- `open_project_window --project D:/xingyuan-gongfang`：成功
- `create_preview_qrcode`：成功，包体约 16 MB
- 预览二维码：`D:/xingyuan-gongfang/.cache/preview-qr-clipboard.png`（含剪贴板自动识别）
- `project.private.config.json` 的 `setting.urlCheck=false`（本地测试关闭域名校验）
- 新增：导入页打开时自动读取剪贴板中的 12 位取件码并自动取件（`onShow` + `uni.getClipboardData`）
- 说明：DevTools 自动化 `miniprogram-automator` 连接成功，但页面跳转被登录/隐私弹层阻塞，未完成模拟点击；剪贴板逻辑已通过编译与代码审查

## 4. Android

```bash
cd D:/lsxy_gacha_app
flutter test      # 35 passed
flutter analyze   # 0 issue
```

已实测（本机 relay + `adb reverse`）：
- 玩家资料导出弹窗「上传取件码」→ 上传成功 → 取件码 → PC claim → consume 410
- MediaProjection 授权/5 秒截帧/OCR 链路通过

本轮未重复启动模拟器跑生产域名上传；上传协议与 PC/小程序一致，Android 端已有对应单测。

## 5. 结论

- 本地 → 生产 relay → 小程序取件链路已贯通。
- PC 冻结版、小程序真实 claim/consume、微信开发者工具编译/预览均通过。
- 剩余未覆盖：
  1. 微信开发者工具内人工点击导入页（当前用真实 claim 集成测试替代）
  2. Android 生产域名上传复测（此前用本机 relay 验证）
  3. 微信公众平台 request 合法域名配置（上线前必须）
