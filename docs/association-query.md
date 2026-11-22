# 元件关联实验汇总接口

`GET /part/{ID}/experiments` 使用请求上下文的当前数据集。授权入口沿用已有 context middleware。每个实验只出现一次；同时直接使用元件、又通过遗传背景关联的实验归入 direct。

参数：`relation` 为 all、direct 或 context，默认 all；`pageSize` 默认 20，范围 1–50；可选 `cursor`。响应为 `{partId,generation,items,total,counts,hasMore,nextCursor,partial}`，实验按编号升序。counts 中 directExperiments、contextExperiments、allExperiments 为整个元件的实验数，不受 relation 筛选影响。

每项为 `{experimentId,name,relation,methodId,methodName,methodState,methodSourceState,evidence,missing}`。evidence 包含同一真实测量记录的 recordId、recordIndex、contextId；recordId 可以为空，recordIndex 从零开始。missing 列出缺少的 method、context 或 part 来源。方法登记状态与原字段状态分别返回：methodState 为 registered、unregistered、missing 或 unknown；methodSourceState 为 absent、null、empty、zero、id 或 unknown。原始编号 0 保留为 0，不能据此生成可用方法链接。存储文本不能区分 null 与字面文本时保留 unknown，不能猜测。

`GET /experiment/summaries?ID=1&ID=2` 接受 1–50 个正整数 ID（重复项去重）。响应为 `{generation,items}`，items 按 ID 升序，每项仅有 `{ID,name,recordCount}`。读取目录元数据与索引标量，不读取完整测量记录。任一请求实验不存在或源与索引不一致，整批失败，不返回残缺的成功列表。

两接口均在同一 generation 下读取并核对来源，GET 不重建索引。分页游标绑定数据集、元件、relation、pageSize 与 generation。422 表示请求或游标格式无效；409 表示游标所属数据集或 generation 已改变，应从第一页重查。业务 404 的 detail 为带 code=object_not_found 的对象，与未部署路由的 detail="Not Found" 区分。503 的 code 为 association_summary_unavailable 或 relationship_index_unavailable，不能当作空结果。完整空集返回 200。

需要配套 Core 并显式重建 schema 2 索引，生成 associationSummaryStatus 与 associationSummaryRevision 元数据。缺少新元数据、存在重复记录编号或无法核对原始行位置时，新汇总不可用；旧 `/part/{ID}/relationships` 的行为不变。完整源态、分页和升级契约见 Core 的 `docs/association-query.md`。
