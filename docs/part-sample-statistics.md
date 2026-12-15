# 元件样本统计

元件详情按实验读取直接关联的样本。服务用同一代关系索引、原始实验记录与通用自描述数据契约（或内置方法释义 Profile）生成结果，报告统计适用性和查全情况。

| 只读入口 | 参数与用途 |
|---|---|
| `GET /api/part/{ID}/sample-statistics/default` | 首屏读取当前元件的默认实验强度。`hasExperiments` 表示当前数据集内有直接关联实验。`ready` 的摘要包含实验、组、值、单位、独立样本数及结构化 `conditions`。完整空集返回 `empty`，覆盖不足返回 `incomplete`。逐条测量由实验详情接口提供。 |
| `GET /api/part/{ID}/sample-statistics/experiments` | `pageSize` 和 `cursor` 用于直接关联候选分页。 |
| `GET /api/part/{ID}/experiments/{experimentID}/sample-statistics` | `generation` 使用候选页的索引代号。返回本实验属于所选元件的组（含可选 `ruleProfile`）、源记录、统计和原因。 |
| `GET /api/part/{ID}/sample-statistics/version` | `experimentID` 确定选区。应用结果和保存 JSON 前重新核对访问权及版本。 |
| `GET /api/experiment/specs/sample-statistics` | 静态只读契约规范入口，不访问数据集磁盘或部署配置，返回 `Cache-Control: no-store` 与实时 Core 派生的 `gpcs-sample-v1` 字段、对照证明束、强度指标规则、护栏约束与标准 CSV 样例（`ruleVersion` 与上述四条查询路由恒等）。 |

`dataVersion` 包含不透明的 `dataset`、`indexVersion` 和引擎规则版本 `ruleVersion`（当前为 `gpcs-sample-v2`，四条路由恒等）。组的 `id` 作用域是当前元件、实验和版本。组中的 `records` 保留源精度和登记单位，`n` 只表示参与等权平均的独立样本数。超出浏览器安全整数范围的原值保留在 `sourceValue`，并在明细中说明。完整结果可得到 `ready` 或 `empty`。规则或独立性无法核实时，`records_only` 提供有归属的记录和原因。覆盖未查全时为 `incomplete`。版本变化返回 409，超过资源上限返回 413，索引不可用或读协调超时返回 503。

## 自描述数据契约与标准 CSV 模板

样本统计已解耦方法编号与方法正文指纹白名单，直接依据实验数据本身的自描述字段判定；外部无源码客户端可通过 `GET /api/experiment/specs/sample-statistics` 获取实时机器可读规范（向后兼容增量演进，仅追加不破坏既有字段语义）：

- **通用自描述契约（`gpcs-sample-v1`）**：实验记录提供 `ReplicateBasis=biological`、组内唯一非空 `Sample`、组内唯一正整数 `BiologicalReplicate`（无单位）与显式 `SampleQC`（`pass`、`exclude`、`fail` 或 `exclude:<原因>`），并至少携带一项可比环境条件。默认标准强度指标为 `RPU`/`RRU`/`RTU`（单位为空或与指标名一致）或单位为 `RPU`/`RRU`/`RTU` 的 `Strength`/`strength`；自定义强度指标可在全局条件中通过 `StrengthMetrics`（分号分隔）显式声明；多元件构建可通过记录级整数 `TargetPartID` 精确归属至目标元件。
- **内置 FlowQC 释义 Profile（`flowqc-rpu-v1`）**：由 `DataSource=FlowQC_RPU processed workbooks` 自动触发，覆盖酵母启动子（Method 40）与酵母终止子（Method 41）工作簿，修订方法正文文本不再阻断统计，同时保留只读 `methodFingerprint` 供溯源。
- **Core CSV `globalColumns` 注意事项**：`ExperimentFactory.createFromCsvFile` 仅在整表全部行取值完全一致时才将 `globalColumns` 写入 `global.tsv`（存在不同值时会静默省略）。因此将 `Medium`、`Strain`、`Time`、`Addition:*` 等可能随行变化的条件放入 `conditionColumns`，仅将全实验恒定的 `ReplicateBasis`、`StrengthMetrics` 放入 `globalColumns`。

单元件强度表最简示例：

```csv
ID,Sample,Context,Part,RRU,BiologicalReplicate,SampleQC,Medium,Strain,Time,Addition:IPTG,ReplicateBasis
R1,Ra005-1,675,706,0.01349,1,pass,M9(gly),MG1655-ALT,5 h,1 mmol/L,biological
R2,Ra005-2,675,706,0.01358,2,pass,M9(gly),MG1655-ALT,5 h,1 mmol/L,biological
R3,Ra005-3,675,706,0.01394,3,pass,M9(gly),MG1655-ALT,5 h,1 mmol/L,biological
R4,Ra005-4,675,706,0.01399,4,exclude:outlier_growth,M9(gly),MG1655-ALT,5 h,1 mmol/L,biological
```

## 数据集、升级与回退

- **访问控制**：已确认公开默认库时设置 `PART_SAMPLE_STATISTICS_PUBLIC_DEFAULT = True`。授权数据集通过同步的 `PART_SAMPLE_STATISTICS_READ_AUTHORIZER(request, contextID)` 返回布尔值 `True`，表示当前请求可读取整库。对象级限制的部署保持样本统计关闭。
- **废弃配置兼容**：`PART_SAMPLE_STATISTICS_RULES` 已弃用，不再用于控制方法指纹白名单。旧部署若仍保留 `None` 或字典值将被平滑忽略；若配置了既非 `None` 又非字典的非法类型，仍返回 `503 sample_statistics_rule_configuration_invalid`。
- **升级要求（重要）**：本版本将 `.relationships/strength-defaults.sqlite3` 结构版本升级至 `_REVISION = 2`（持久化 `conditions`），并移除了旧版无规则提前返回。升级存量库前，**必须**先在独立副本或目标库上使用配套 Core 执行 `python -m cli.rebuild_relationships --static-path <dataset>` 重建并验收，再切换流量；未重建的 `_REVISION = 1` 副本在访问有直接关联实验元件的 `/default` 时将返回 `503 sample_statistics_index_unavailable`，绝不静默读取旧缓存。
- **回退步骤**：如需回退，先回退 Web，再回退 Core 与 API，随后在回退后的 Core 版本上重新执行 `python -m cli.rebuild_relationships --static-path <dataset>` 恢复 `_REVISION = 1`。
