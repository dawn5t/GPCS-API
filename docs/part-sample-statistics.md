# 元件样本统计

元件详情按实验读取直接关联的样本。服务用同一代关系索引、原始实验和方法生成结果，报告统计适用性和查全情况。

| 只读入口 | 参数与用途 |
|---|---|
| `GET /api/part/{ID}/sample-statistics/default` | 首屏读取当前元件的默认实验强度。`hasExperiments` 表示当前数据集内有直接关联实验。`ready` 的摘要包含实验、组、值、单位和独立样本数。完整空集返回 `empty`，覆盖不足返回 `incomplete`。逐条测量由实验详情接口提供。 |
| `GET /api/part/{ID}/sample-statistics/experiments` | `pageSize` 和 `cursor` 用于直接关联候选分页。 |
| `GET /api/part/{ID}/experiments/{experimentID}/sample-statistics` | `generation` 使用候选页的索引代号。返回本实验属于所选元件的组、源记录、统计和原因。 |
| `GET /api/part/{ID}/sample-statistics/version` | `experimentID` 确定选区。应用结果和保存 JSON 前重新核对访问权及版本。 |

`dataVersion` 包含不透明的 `dataset`、`indexVersion` 和 `ruleVersion`。组的 `id` 作用域是当前元件、实验和版本。组中的 `records` 保留源精度和登记单位，`n` 只表示参与等权平均的独立样本数。超出浏览器安全整数范围的原值保留在 `sourceValue`，并在明细中说明。完整结果可得到 `ready` 或 `empty`。规则或独立性无法核实时，`records_only` 提供有归属的记录和原因。覆盖未查全时为 `incomplete`。版本变化返回 409，超过资源上限返回 413，索引不可用或读协调超时返回 503。

## 数据集与部署

- 已确认公开默认库时设置 `PART_SAMPLE_STATISTICS_PUBLIC_DEFAULT = True`。授权数据集通过同步的 `PART_SAMPLE_STATISTICS_READ_AUTHORIZER(request, contextID)` 返回布尔值 `True`，表示当前请求可读取整库。对象级限制的部署保持样本统计关闭。
- `PART_SAMPLE_STATISTICS_RULES` 以候选响应中的数据集标识为键，值包含 `version` 和 `methodFingerprint`。启用前核对数据集来源、方法 40 的有序步骤名称和正文及其适用批次。方法指纹由这些步骤的 UTF-8 JSON 数组计算，与 HTTP 返回链接无关。候选和原记录也可用于核对规则未启用的库。
- 使用配套的 Core、API 和 Web。按现有维护命令在独立副本上重建关系索引并验收，再依次启用 Core/API 和 Web。需要回退时先回退 Web，后回退 Core/API。升级已有库时，显式重建会首次生成 `.relationships/strength-defaults.sqlite3`。后续通过仓储保存或删除实验时同步更新对应摘要。默认查询按当前关系索引版本读取，摘要缺失或版本不一致时可重新执行重建。
