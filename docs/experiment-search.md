# 实验条件检索接口

`GET /experiment/search` 使用请求上下文的当前数据集。授权入口沿用已有 context middleware，完成该数据集范围内的筛选后才计数和分页。

参数：重复 `host`；最多三个 `condition` JSON 字符串（`field`、`op`、`value`、可选 `unit`、可选 `scope`）；`pageSize` 默认 20，范围 1–50；可选 `cursor`。scope 为 experiment、record 或 effective，默认 effective。op 为 eq、contains、lt、lte、gt、gte。示例条件：

```json
{"field":"Time","op":"eq","value":5,"unit":"h","scope":"effective"}
```

多个宿主取并集，条件取交集，宿主与记录条件在同一记录命中。数值单位不猜测、不换算；缺省单位仅匹配原单位为空的数值。完整语义及限额见配套 Core 的 `docs/experiment-search.md`。

响应为 `{items,total,hasMore,nextCursor,generation}`。items 按 experimentId 升序；每项为 `{experimentId,name,methodId,contextIds,recordIds,conditions}`，conditions 为 `{name,value,unit,scope,recordId}`。输出 scope 额外包含 context，专用于该记录的宿主证据。每项最多提供一个已核对的真实命中记录，recordIds 不表示全部测量。methodId 为实验登记值，可为空；存在登记编号不表示方法详情必然可读取。

`nextCursor` 非空时携带原参数继续查询；各页保持同一数据 generation。409 表示数据已改变，应从第一页重查；503 表示索引尚未重建、正在维护或源证据不一致，不能视为“没有结果”；422 表示请求无效。合法、完整的空结果返回 200 和 total=0。

需要配套升级 Core 和 API，并在停写后为每个数据集重建 schema 2 关系索引。GET 不自动重建。升级及回退按照 Core `docs/experiment-search.md` 和本库 [部署说明](deployment.md) 执行。旧 `/experiment/view`、`/experiment/detail/{ID}` 的契约保持。
