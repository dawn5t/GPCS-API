# 配套升级、原件备份与回退

此版本 API 依赖配套 Core 的关联查询、标注和默认强度选择能力。两份 PR 先合并 Core，再合并 API；部署时整体切换配套版本。

## 升级顺序

1. 停止全部 API worker 及会写入同一数据集的脚本，记录当前 Core/API 版本。
2. 备份数据集、配置文件和原件归档目录；确认备份中既有原件内容，也有上传记录。
3. 更新两库，在部署环境的 settings 中核对数据路径和 `ORIGINAL_FILES_ROOT`，让服务账户具备所需读写权限。
4. 用新版 Core 的维护命令为每个已有数据集重建关系索引，再启动 API。
5. 检查一个已有元件的详情、默认强度、关系分页，以及已归档原件的列表和下载。未归档历史元件没有可下载原件，不能据此判断升级失败。

```sh
python -m cli.rebuild_relationships --static-path /path/to/dataset
```

运行环境需能导入 Core 的 src，路径填写实际数据集的 `config.staticResource.staticPath`。索引重建和序列标注的详细用法，分别见 Core 的 `docs/deployment.md`、`docs/sequence-annotations.md`。

## 接口与数据兼容

Core 列表查询已改用通用 propertyDetails。API 从其中提取默认强度，列表 strengthSummary 和详情 strengthDisplayDefault 继续承担页面展示用途。

详情响应移除 featuresVersion、sequenceSha256 和持久化 feature.id。网页需要按当前响应的位置生成标注选择 key，并在数据刷新时清除旧选择。measurementID 移除 content-v1: 前缀，保存过旧标识的外部程序需重新读取。

旧序列文件在读取时转换，显式保存时写入新格式。旧摘要失配的标注保留为 stale，历史内容及原件来源保留。未知版本、损坏 JSON 或不合法的标注结构返回 422，需先核对源记录。Python 标注编辑改为 index 和 expectedFeature 参数，详见 Core 的 docs/sequence-annotations.md。

## 原件目录与备份

`ORIGINAL_FILES_ROOT` 应位于静态数据目录之外，不作为静态目录公开。保留默认值 None 时，归档放在各数据集同级的 `.gpcs-originals` 下；也可指定独立的私有目录。

API 的请求上下文通过 `originalFilesRoot()` 读取 settings.ORIGINAL_FILES_ROOT，上传、原件列表和下载将该值与数据集路径显式传给 OriginalFileStore。原件目录由 API 配置管理。

调用 Python 接口的脚本需将 `BaseServiceConfig(originalResourcePath=...)` 改为在 API 原件存储入口传入目录，即 `OriginalFileStore(staticResourcePath, originalRoot)`。上传流程也可通过 originalRoot 关键字指定目录。使用相同数据集路径和归档根目录时，既有归档及上传关联可继续读取。

备份整个归档根目录，包含各数据集下的 `objects` 原件内容和 `uploads` 上传记录，而不只是其中一类。数据集中的来源关联也要一并备份。归档按数据集绝对路径区分，恢复时应保持原路径；迁移数据路径不能只复制原件目录，需另行安排关联迁移。

原件归档从新上传开始。历史上没有保存的文件不能自动找回，缺失的标注也不能仅靠裸序列保证恢复。

## 回退

停止所有相关进程，先保存当前数据副本，再配套恢复旧 Core/API、升级前的数据、配置和原件。不要混用新旧写入进程，或只回退代码后继续用旧模型写新数据。

恢复升级前备份会撤销升级后的新增和修改；需先保存并安排处理这些改动。默认强度属于展示选择，不代表标准测量认证。

## 已知问题

本地诊断中曾出现约两分钟的响应头等待，根因尚未定位；后续正式验证未复现。此问题仍保留，不作为已解决事项。

## 强度选择接口配套更新

Core 的 StrengthSelection.reason 已改名为 selectionOutcome，表示默认强度的选择结果。直接使用此 Python 属性的脚本需同步更新，API 与 Core 应配套升级。

API 属性响应模块由 service.part_strength 改名为 service.part_property，直接导入旧模块的脚本需更新路径。HTTP 的 strengthSummary.reason 保留原名和取值，通过序列化别名输出，现有 Web 无需修改。OpenAPI 已说明每个结果的含义；这一兼容别名仅用于 HTTP 输出。
