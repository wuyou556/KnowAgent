# KnowAgent 工具手册

## 主 Agent

参数后的 `*` 表示必填。主 Agent 自动向除 `load_skill` 外的工具提供调用上下文。以下注册项均关闭自动重试。参数类型和取值范围见 `app/tools` 内各工具的参数模型。

| 工具 | 权限 | 超时（秒） | 参数 | 用途 |
| --- | --- | --- | --- | --- |
| `compare_knowledge_points` | `read` | 15 | `knowledge_points*` | 对照 2 至 4 个知识点或指定章节。 |
| `create_practice_questions` | `read` | 75 | `knowledge_point_ids*`、`question_count`、`difficulty`、`question_type` | 根据已有知识生成练习题。 |
| `get_knowledge_content` | `read` | 10 | `knowledge_point_id*`、`chapter_keys*` | 读取指定章节正文。 |
| `get_knowledge_outline` | `read` | 10 | `knowledge_point_id*` | 获取知识点目录和章节定位键。 |
| `get_user_context` | `read` | 10 | 无 | 获取当前用户的习惯摘要。 |
| `get_user_context_category` | `read` | 10 | `category_name*` | 获取指定分类下的用户习惯。 |
| `list_import_attachments` | `read` | 10 | `filename`、`source_type`、`page` | 查找当前会话可导入的附件。 |
| `list_knowledge_outline` | `read` | 10 | 无 | 查看当前用户的分类和知识点结构。 |
| `list_recent_knowledge_points` | `read` | 10 | `limit`、`days` | 查看近期创建的知识点。 |
| `load_skill` | `read` | 5 | `name*` | 按名称加载 Skill。 |
| `prepare_knowledge_draft` | `task` | 120 | `source_message_id*` | 将指定消息的附件整理为待审草稿。 |
| `read_chat_image` | `read` | 40 | `source_message_id*` | 查看当前会话中的图片附件。 |
| `read_chat_pdf` | `read` | 250 | `source_message_id*` | 查看当前会话中的 PDF 附件。 |
| `read_context_result` | `read` | 30 | `reference_id*`、`offset` | 分页读取当前会话的外置工具结果。 |
| `retrieve_knowledge` | `read` | 45 | `queries*`、`top_k`、`category` | 按语义召回相关知识片段。 |
| `search_knowledge_points` | `read` | 10 | `keyword*` | 按标题搜索知识点并返回 ID。 |
| `summarize_conversation` | `task` | 5 | 无 | 总结当前会话的文字消息。 |

## 笔记整理专属工具

这组工具由知识导入工作流的 `organize_markdown` 节点绑定。每次运行建立独立内存工作区，初始版本为 `0`，`p1` 持有全部原文，`c0` 代表「待定」。模型提交短 ID 和局部编辑，服务端按 H1 分类、H2 知识点和 H3 及以下正文生成待审草稿。

| 作用范围 | 工具 | 必填参数 | 用途与约束 |
| --- | --- | --- | --- |
| 内存工作区 | `note_read` | `mode`。`blocks` 需 `ids`，`search` 需 `query` | `catalog` 查看目录，`categories` 查分类，可用 `query` 筛选名称，`search` 搜原文，`blocks` 读局部。通过 `offset` 续读，响应返回 `v` 和下一页位置。 |
| 内存工作区 | `note_insert` | `v`、`ops`。`category` 需 `title`，`point` 需分类 ID，`block` 需 `point` 和 `text` | 提出分类、新增草稿知识点或插入最多 500 字的段落或小标题。 |
| 内存工作区 | `note_delete` | `v`、`ops`，每项需 `id` 和 `reason`。`duplicate` 需 `keep` | 清理完全重复的原文段落或标题、独立页码、新增块或空知识点。 |
| 内存工作区 | `note_update` | `v`、`ops`，每项需 `op` 和 `id`。`move` 需 `point`，`replace` 需 `old` 和 `new` | 调整标题及分类、按块移动，或替换普通段落里唯一匹配的局部文字。`through` 表示连续移动的最后一个块。 |

写入批次最多 12 项，全批成功后工作区版本加一并返回受影响的 ID。一次整理最多 60 秒、12 次模型调用及 24 次工具调用。每次模型输出最多 1,024 tokens。原文超过 120,000 字符或 1,500 块时直接生成待定草稿。含引用定义的文档按整块处理，其他复杂 Markdown 块也只能整体移动。模型回复「完成」后服务端验证原文覆盖和草稿结构。有技术故障或最终校验失败时，以原文生成待定草稿供用户审核。
