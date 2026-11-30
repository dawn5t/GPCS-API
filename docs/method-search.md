# 方法正文检索

`GET /method/search?text=yeast&pageSize=20` 在当前请求上下文的数据集中查询方法标题、步骤名称和步骤 description。text 必须为非空文本，最多512字符；去除首尾空格后忽略大小写作包含匹配，保留来源原文。pageSize默认20，范围1–50；可选cursor继续同一查询。

响应 `{items,total,hasMore,nextCursor,generation}`。items按methodId升序，每项 `{methodId,name,steps}`；steps为命中步骤的 `{index,name,description}`，index为原方法中从1开始的步骤编号，description保留完整原文。标题命中也纳入结果，此时无命中步骤可以steps为空。不会用标题命中推断实验曾实际使用该方法。

Core公开入口为 `MethodQuery(config).search(text,pageSize=20,cursor=None)`，返回独立类型化MethodSearchPage/Item/Step。小目录直接在同一同步generation读取锁中扫描源方法，不新增持久索引，也不逐方法发HTTP。源方法更新沿用既有关系维护批次，使旧游标失效。游标绑定查询、pageSize及当前generation；继续时必须携带相同查询。

409表示数据变化，应重查第一页；503表示索引不可读、未重建或方法正文不能完整读取；422表示请求非法。权限拒绝保持入口状态，不能转为空列表。当前数据集范围内全部筛选后才计算total和分页。使用Task5的schema2关系索引和配套Core/API；本功能没有额外索引迁移，见 [实验搜索说明](experiment-search.md)。
