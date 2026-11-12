# 方法文档导出

接口为 `GET /api/method/document/{ID}?format=md|pdf|docx`，从当前有权限访问的数据集读取方法，导出元数据、操作步骤和引用。Markdown 保留公式源码，PDF 提供可选择的文字和排版后的公式，Word 将受支持的公式转换为可编辑的 Office Math。导出的是当前方法的阅读文档，不是原上传文件，也不保证重新上传后能还原。

## 部署配置

安装 Pandoc；导出 PDF 还需要 Chromium/Chrome 和中文字体（Linux 可安装 Noto Sans CJK SC）。包含图片的文档需要安装 `requirements-documents.txt`。在 API 的 `METHOD_DOCUMENTS` 设置中配置 `pandoc`、`chromium` 的可执行文件路径，配置入口见 `src/settings.template.py`。部署时固定转换器版本，升级后重新验证样例。

默认每个 API worker 最多同时转换 2 个文档，总期限 30 秒。方法文本上限 2 MB，单图上限 2 MB 和 400 万像素，图片合计上限 10 MB，输出文件上限 20 MB；对应配置字段见 `src/workflows/method_documents.py` 的 `DocumentOptions`。

图片支持嵌入的 PNG/JPEG；使用 `assets/相对路径` 时，需将 `assetRoot` 配置为允许读取的资源目录。外部图片地址、任意本机路径和原始 HTML/TeX 片段会被拒绝；公式使用 `$...$` 或 `$$...$$`，不保证支持任意 LaTeX 宏。转换失败会指出方法及相关步骤，避免静默遗漏内容。

缺少转换器或图片支持时返回 503，转换繁忙时返回 429，内容超限返回 413，转换超时返回 504。不支持的内容或转换警告返回 422。客户端取消请求后，已开始的转换可能继续至完成或超时。

## 配套升级与验证

先更新兼容的 Core，再启用新方法写入。新步骤文件使用带版本标记的转义方式保存反斜杠；旧文件中的歧义公式需对照原件修正。新文件落盘后的回退要求见 Core 的 `docs/method-operation-storage.md`；整体升级顺序见[部署说明](deployment.md)。

API 沿用现有单 worker 的源数据读写顺序，先完整读取方法，再在线程池中转换。文档转换并发不等于支持多个 worker 同时修改源数据。

运行 `test/test_method_documents.py` 前，设置 `GPCS_TEST_PANDOC` 和 `GPCS_TEST_CHROMIUM` 为实际可执行文件路径，并在测试环境安装 `pypdf` 和图片依赖。未配置转换器的测试会明确跳过；验收应确认三种格式均实际执行，并打开 Word 成品检查公式编辑能力。
