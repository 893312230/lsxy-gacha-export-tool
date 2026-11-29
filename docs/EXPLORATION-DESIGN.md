# 探索情况：游戏模型 vs 小程序设计

> 结论先行：**小程序当前的「单一探索百分比」是简化模型，不足以表达游戏内的探索数据。**
> 建议保留该数值用于排行榜，同时新增「按区域的探索进度」；采集端已经按这个模型输出。

## 1. 游戏侧模型（协议 + 客户端文本证据）

协议（`D:\ap_work\proto_dump\out\WorldMap.proto.txt`）：

```proto
message ExplorationMapInfo {
  uint32 map_id = 1;   // 区域
  uint32 lv = 2;       // 该区域探索等级
  uint32 exp = 3;      // 该区域探索经验
  uint32 time = 4;
  repeated uint32 rewards = 5;
}
message ExplorationMissionInfo {
  uint32 exploration_id = 1;
  uint32 num = 2;       // 已完成数量
  bool complete = 3;
}
message SCExplorationSync {
  repeated ExplorationMapInfo map_info = 1;
  repeated ExplorationMissionInfo mission_info = 2;
  bool login = 3;
}
```

客户端静态文本（`E:\ap_extract\wiki_site\static_text_keys.json`）：

- `探索度`、`探索等级`、`探索记录`
- `再解锁1个探索记录,就可获得下一阶段`
- `新芽山谷-探索完成`（区域级完成态）

→ 游戏内探索是**按区域（map_id）的等级/经验 + 探索任务/记录进度**，不是单一全局数值。

## 2. 小程序现状（`D:\xingyuan-gongfang`）

- `profile.explorationProgress`：0～100、一位小数，玩家手填或 provider 导入（`src/utils/exploration.js`）。
- 排行榜 `exploration` 类型直接用这个百分比。
- 没有区域、探索等级、任务完成数、数据来源/版本。

## 3. 差距判断

| 维度 | 游戏 | 小程序 | 结论 |
|---|---|---|---|
| 区域进度 | 每 `map_id` 有 lv/exp/rewards | 无 | **缺** |
| 探索等级 | 区域级 `lv` | 无（与百分比混为一个数） | **缺** |
| 探索任务/记录 | `mission_info` 完成数 | 无 | **缺** |
| 全局百分比 | 未在协议中看到单一全局字段 | 唯一字段 | 口径不明，可能是玩家目测 |
| 排行榜 | — | 单一百分比 | 可保留，作为聚合值 |

**判定**：当前设计作为"轻量展示/排行榜"可用，但作为"探索情况导入"不正确/不完整；需要区域维度。

## 4. 推荐模型（已按此实现采集与本地导入）

```jsonc
// 小程序本地补充数据（xy_player_extra_v1，不进 userSync/CAS）
{
  "explorations": [
    { "mapId": "name:新芽山谷", "name": "新芽山谷", "percent": 45.6, "level": 2, "missionsDone": 8, "missionsTotal": 12 }
  ],
  "ownedCharacterCount": 7,
  "ownedChiboCount": 12,
  "ownedSoulCount": 3
}
```

- `explorationProgress` 继续保留：优先用官方全局值；没有时按区域加权平均，并在 UI 标注"估算"。
- 排行榜继续用 `explorationProgress`，不破坏现有玩法。
- 区域 `mapId` 在 M0 确认游戏内区域 ID 后从 `name:<区域名>` 迁移为真实 `map_id`。
- 云端同步：当前 extras 只在本机保存（避免改动 `userSync` 的 profile 快照签名）；跨设备同步需单独扩展协议。

## 5. 已落地

- 采集器：`screens/exploration.py` 同时解析全局百分比、探索等级、分区百分比 → `capture.json`。
- 小程序：`src/stores/playerExtra.js` + 导入归一化 + 个人页区域列表/数量兜底；全量 189 文件 / 3226 测试通过。
- 计数：奇波/灵子/角色数量作为轻量兜底，列表为空时用于展示。

## 6. M0 实机结论（2026-11-28）

已在 PC 客户端实测（截图 `out/screens/m0_explore_panel.png`）：

- 「探索度」是**按子区域**的百分比：雾叶密林 0%、倚风林地 0%、狼嚎平原 1%；
- 区域等级显示为 `LV.0`（新芽山谷），不是账号级；
- 同屏还有收集/挑战计数：奇波解谜 0/28、探索挑战 0/25、乌咪 0/11、星律 0/12、星结奇波 1/33、星脉激活 0/3、建造增效设施 0/4、强敌挑战 0/3、拍照点 0/2。

→ 单一全局百分比确实不正确；采集器已按「区域名 + 探索度N% + LV.N」解析，全局值用区域平均（当前 0.3%）并在小程序标注为估算。

仍未确认：区域名与真实 `map_id` 的映射（当前用 `name:<区域名>` 占位）。
