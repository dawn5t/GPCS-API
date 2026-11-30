# 方法 Markdown 导出

`GET /api/method/document/{ID}`（或 `?format=md`）从当前有权限访问的数据集直接生成 UTF-8 Markdown，包含名称、编号、日期、作者、编号步骤和引用。PDF、Word 等格式返回 422。此功能无需 Pandoc、Chromium、Pillow 或专用字体，不创建转换临时文件。

步骤正文保留 Markdown 与公式源码，不执行 HTML/TeX、不读取图片资源。嵌入图片及外部、相对图片引用按原文保留；相对图片可能需要用户自行携带。用户可在支持公式的本地阅读器中排版或另存 PDF，显示效果取决于阅读器。

导出的是当前方法的阅读文档，不是原上传文件，不保证重新上传后能还原。网页预览继续执行自身的内容净化和图片限制。

## 配置与升级

`METHOD_DOCUMENTS` 只配置 `maxInputBytes` 和 `maxOutputBytes`，默认分别为 2,000,000 和 20,000,000 字节；前者限制方法文本字段合计，后者限制最终 Markdown。超限返回 413，方法不存在返回 404。下载响应使用附件文件名、`no-store` 与 `nosniff`。

未配置 `METHOD_DOCUMENTS` 时使用默认限额。需要调整时，在 API 设置中提供上述两个字段，值须为正整数。

先更新配套 Core，再更新 API 并启用新方法写入。Core 须支持无标记旧步骤文件及 v2 转义格式，并对未知版本明确报错。旧文件中的歧义公式需对照原件修正。回退要求见 Core 的 `docs/method-operation-storage.md`，整体升级顺序见[部署说明](deployment.md)。API 使用单 worker 保持现有源数据读写顺序。

## 验证

运行 `test/test_method_documents.py`，无需设置转换器路径或安装图片、PDF 测试依赖。覆盖中文元数据、步骤与公式原文、图片引用、当前数据集、大小限制、格式拒绝及源文件读取顺序。网页另外验证单项 .md、多选 ZIP、取消和部分失败重试。
