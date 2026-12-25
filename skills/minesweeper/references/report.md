# 分级、报告与历史复核

## 证据状态先于优先级

- confirmed 已确认。契约、对应版本的位置和影响有直接证据。可由静态逻辑充分证明的结论注明 `inferred`（静态依据），依赖运行或环境数据的结论注明 `measured`（实测证据）；仅靠推测的线索标注 `guess` 且不得定为 confirmed。
- pending 待验证。写明缺哪项事实、由什么材料判定。优先级为 null。
- resolved 已解决。原条件已得到处理，且有本版本验收证据。保留原编号，优先级为 null。仅从新报告消失的记录视为未复核。

| 优先级 | 发布建议 | 判断依据 |
|---|---|---|
| P0 | 建议阻断 | 已证实不可恢复的数据损失、核心服务整体不可用或明确触发发布红线 |
| P1 | 发布前处理 | 关键路径结果错误或大范围功能退化，缺少可靠替代方案 |
| P2 | 近期处理 | 局部影响，可恢复或有可靠绕行方案 |
| P3 | 计划优化 | 已有证据表明额外维护或操作成本，影响有限 |

同一根因用稳定的编号，如 EXPORT-LIMIT。不要把行号、优先级或排序写入编号。历史复核时核对编号背后的根因，编号变化需先人工对应；已解决项重新出现时注明回归。不同范围的结果不直接计算改善比例。

## JSON 示例

```json
{
  "project": "sample",
  "revision": "v2",
  "mode": "focus",
  "scope": "导出模块",
  "gaps": ["未复核历史版本"],
  "findings": [
    {
      "id": "EXPORT-LIMIT",
      "status": "confirmed",
      "priority": "P2",
      "location": "export.py:42",
      "evidence": "契约允许 100 条，当前版本的边界测试显示该数量被拒绝",
      "impact": "用户需拆成两批导出",
      "action": "统一上限判断并核对 99、100、101 条的结果"
    }
  ]
}
```

待验证项另填 missing 说明缺失证据，已解决项另填 verification 记录验收结果。两者都保留原影响和后续动作。以空数组表示无已知覆盖缺口或无记录。

```text
python -B "<skill-dir>/scripts/minesweeper.py" validate "current.json"
python -B "<skill-dir>/scripts/minesweeper.py" compare "previous.json" "current.json"
```

compare 先验证两份报告，再按同项目的稳定编号对照。新增记录不代表新引入，消失记录不代表已解决。范围或缺口变化时先核对覆盖差异。脚本不判断证据真伪，不能替代复核。
