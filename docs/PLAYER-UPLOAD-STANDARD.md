# 玩家资料上传 / 小程序对接标准（v1，暂停使用）

> 2026-11-29：Android 导入与小程序对接暂停；本文件仅作为历史契约备查，PC 端不再提供上传/取件码入口。

> 目标：采集端（Windows / Android）把玩家资料 JSON 上传到中转服务，生成 12 位取件码；
> 小程序取件、预览、确认导入后删除服务器副本。上传是**可选链路**，不替代本地 JSON 导入。
>
> 服务端实现：`D:/蓝色星原/lsxy_relay`；本文件是 PC、Android、小程序三端共同遵守的契约。

## 1. 边界与安全

- 只上传**玩家资料**（UID/昵称/数量/角色强化/探索），不上传截图、账号密码、登录态。
- 中转只做临时传递：默认 TTL 15 分钟，确认导入后立即消费删除；过期自动清理。
- 取件码是 bearer secret：12 位 Crockford Base32，显示为 `XXXX-XXXX-XXXX`；
  服务端只存 HMAC，payload 用 AES-256-GCM 加密，不落明文。
- 首版不绑定 openid；泄露取件码即可领取。需要“仅本人”时后续用 `wx.login`/云函数代理绑定。
- 生产必须 HTTPS；小程序需把域名加入微信公众平台 **request 合法域名**。
- 可选 `RELAY_UPLOAD_TOKEN`：私有部署时上传端带 `Authorization: Bearer <token>`。

## 2. 玩家资料 Schema：`lsxy-player/v1`

```jsonc
{
  "schemaVersion": "lsxy-player/v1",
  "kind": "playerProfile",
  "source": "ui-ocr",
  "exportedAt": 1795843765597,

  "uid": "10000000001",
  "nickname": "星临者",
  "avatarBid": "199001",
  "playerPlayDays": 2,               // 可选；playerCreatedAt 自 0.8.2 起不再采集/导出

  "ownedCharacterBids": ["199001", "108001", "108002"],
  "ownedCharacterCount": 7,          // 可选
  "ownedChiboIds": ["500110"],       // 可选，完整奇波名录
  "ownedChiboCount": 4,              // 可选
  "ownedSoulIds": ["soul-1-221"],    // 可选，完整灵子名录
  "ownedSoulCount": 37,              // 可选

  "buildsByCharacterBid": {
    "108001": { "level": 12, "ascend": 1, "bond": 0, "weapon": 0, "armor": 0,
                "equipScore": 0, "skillLevels": { "1": 1, "2": 1, "5": 10 } },
    "108002": { "weapon": 80, "armor": 90, "equipScore": 100, "level": 40 }
  },

  "soulBuildsById": {                // 可选，灵子养成
    "soul-1-221": { "level": 1, "advance": 0 }
  },

  "explorations": [
    { "mapId": "name:狼嚎平原", "name": "狼嚎平原", "percent": 1.0, "level": 0,
      "missionsDone": null, "missionsTotal": null }
  ]
}
```

### 字段约束

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| `schemaVersion` | string | 是 | 固定 `lsxy-player/v1` |
| `kind` | string | 是 | 固定 `playerProfile` |
| `uid` | string | 是 | 5~20 位数字 |
| `nickname` | string | 否 | ≤32 字，默认「星临者」 |
| `avatarBid` | string | 否 | ≤32 字符，默认 `199001` |
| `playerCreatedAt` | string/null | 否 | 旧字段，仅兼容历史数据；0.8.2 起 PC 工具不再生成 |
| `playerPlayDays` | int/null | 否 | 0~100000 |
| `ownedCharacterBids` | string[] | 否 | ≤500，去重，`[A-Za-z0-9_-]` |
| `ownedChiboIds` | string[] | 否 | ≤1000，去重，奇波图鉴 ID |
| `ownedSoulIds` | string[] | 否 | ≤1000，去重，灵子图鉴 ID（`soul-...`） |
| `ownedCharacterCount` / `ownedChiboCount` / `ownedSoulCount` | int | 否 | 0~100000 |
| `buildsByCharacterBid` | object | 否 | ≤500 项；键同 BID 规则 |
| `soulBuildsById` | object | 否 | ≤1000 项；键为灵子 ID |
| `builds.*.level` | int | 否 | 1~90 |
| `builds.*.ascend` | int | 否 | 0~6 |
| `builds.*.bond` | int | 否 | 0~10 |
| `builds.*.weapon` | int | 否 | 0~80 |
| `builds.*.armor` | int | 否 | 0~90 |
| `builds.*.equipScore` | int | 否 | 0~110（自制评分 v1 为 0~100） |
| `builds.*.skillLevels` | object | 否 | ≤50 项，键为数字字符串，值 0~50 |
| `soulBuilds.*.level` | int | 否 | 0~100 |
| `soulBuilds.*.advance` | int | 否 | 0~100 |
| `explorations` | array | 否 | ≤100 项 |
| `explorations[].mapId` | string | 是 | ≤64 |
| `explorations[].name` | string | 否 | ≤32 |
| `explorations[].percent` | number | 是 | 0~100，保留 1 位小数 |
| `explorations[].level` | int/null | 否 | 0~100 |
| `explorations[].missionsDone/Total` | int/null | 否 | 0~100000 |

服务端会**丢弃未知字段**（包括误传的 `gachaRecords`/`gachaPools`）；抽卡请走独立上传。

### 中转只回传「实际提供」的数据域

小程序把「字段存在」当作整段替换。中转 `sanitize_player_payload` 只输出请求里实际提供的
`ownedCharacterBids` / `ownedChiboIds` / `ownedSoulIds` / `buildsByCharacterBid` /
`soulBuildsById` / `explorations`；未提供的域在 claim 结果里**缺席**，不会补空数组，
因此只上传名片/计数不会清空小程序已有列表。显式传入空数组/空对象仍会保留（用于用户主动清空）。
`explorationProgress` 也会透传，不再被丢弃。

### 名录完整性

小程序导入对「拥有列表 / 养成」是**整段替换**。因此采集端只在对应名录收齐时
才发送 `ownedCharacterBids` / `ownedChiboIds` / `ownedSoulIds` / `buildsByCharacterBid` /
`soulBuildsById`；未收齐时宁可不发，也不能把小程序已有的拥有标记清空。

- 角色/奇波：背包数量可读时，已采集条目数必须达到该数量；未读到数量时由用户勾选「名录完整」。
- 灵子：背包「库存」是份数（含重复），去重后的种类数无法与之比较，以用户勾选为准。
- 有未匹配 BID/ID 的行时视为未收齐。

## 3. API

### 3.1 创建取件码

```http
POST /v1/player-sessions
Content-Type: application/json
Authorization: Bearer <RELAY_UPLOAD_TOKEN>   # 可选

<lsxy-player/v1 payload>
```

成功 `201`：

```json
{
  "code": "ABCD-EFGH-JKMN",
  "expiresAt": 1795844665597,
  "kind": "player",
  "characterCount": 7
}
```

### 3.2 取件（可重复预览）

```http
POST /v1/player-sessions/claim
{"code":"ABCD-EFGH-JKMN"}
```

成功 `200`：

```json
{
  "payload": { ...lsxy-player/v1... },
  "expiresAt": 1795844665597,
  "kind": "player"
}
```

### 3.3 消费（确认导入后删除）

```http
POST /v1/player-sessions/consume
{"code":"ABCD-EFGH-JKMN"}
```

成功 `200`：`{"ok":true,"kind":"player"}`；之后再次 claim 返回 `410`。

### 3.4 错误码

| HTTP | code | 含义 |
|---|---|---|
| 400 | `invalid_json` / `invalid_schema` / `invalid_kind` / `invalid_player` | 格式或字段非法 |
| 401 | `unauthorized` | 上传 token 错误 |
| 410 | `code_unavailable` | 取件码无效/过期/类型不匹配 |
| 413 | `payload_too_large` | 超过服务端上限 |
| 429 | `rate_limited` | 创建/领取/消费过频 |
| 503 | `relay_busy` / `code_unavailable` | 活跃会话过多/生成冲突 |

抽卡记录继续使用既有 `/v1/import-sessions`；**两种取件码不能交叉领取**。

## 4. 小程序对接流程

1. 用户在采集端点「上传并生成取件码」，得到 `XXXX-XXXX-XXXX`。
2. 小程序导入页打开时会自动读取剪贴板中的 12 位取件码并取件；也可手动输入 → `POST /v1/player-sessions/claim`。
3. 用现有 `normalizePlayerProfilePayload(payload, {characters,chibos,souls})` 校验/归一化；
   校验失败不要写库，并提示重新上传。
4. 展示预览（昵称/UID/角色数/强化数/探索区域），用户确认。
5. 调用现有 `replacePlayerDataFromImport(data, stores)` 写入本机资料；
   `playerExtra`（探索区域/数量）仍走本地 store。
6. 导入成功后 `POST /v1/player-sessions/consume` 删除服务器副本；失败可重试 claim。
7. UID 覆盖规则：JSON 有 UID 时以 JSON 为准；空 UID 才允许页面手填。

## 5. 采集端实现约定

- PC：`src/lsxy_capture/relay.py` + `/api/relay/upload-player`；页面「上传并生成取件码」。
- Android：`RelayService.uploadPlayer` → `/v1/player-sessions`；玩家资料导出弹窗提供上传入口。
- 两端都强制 HTTPS；仅 `127.0.0.1`/`localhost` 允许 HTTP 调试。
- 上传前先本地校验 `uid` 非空；失败不阻塞本地 JSON 导出。
- 取件码只展示一次，可复制；TTL 以服务端返回为准。

## 6. 生产部署

- 中转地址：`https://relay.xgbd.com.cn`
- 证书：Let's Encrypt，有效期至 2027-02-26，复用现有 Nginx/certbot 目录
- 上传需要 `RELAY_UPLOAD_TOKEN`；Token 放在部署机的环境变量/密钥文件中，
  不要提交到仓库。
- 小程序 `src/config/env.js` 已填 `relayBaseUrl`
- 还需在微信公众平台把 `https://relay.xgbd.com.cn` 加入 request 合法域名

## 7. 版本演进

- 字段只增不减；新增字段必须可选，旧小程序忽略未知字段。
- 破坏性变更升级为 `lsxy-player/v2`，服务端按 `schemaVersion` 分流。
- 自制装备评分公式变化不改变 schema；`equipScore` 仍是 0~110 的整数。
