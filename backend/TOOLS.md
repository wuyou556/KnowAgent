# 主 Agent 工具手册

本文面向 KnowAgent 开发者，维护主 Agent 实际注册的工具清单和稳定契约。新增或修改工具后，应同步更新本文件并运行工具目录契约测试。

## 1. 运行与安全约定

- 注册入口为 `backend/app/bootstrap/agent.py` 中的 `register_all_tools`，主 Agent 启动时使用该函数注册本手册中的全部工具。
- 每个工具以 `ToolSpec` 描述，模型参数由 Pydantic Schema 转成 JSON Schema。参数模型必须拒绝额外字段，并为每个字段写清范围和用途。
- 用户、会话等授权范围从服务端 `AgentContext` 读取。模型参数不得接收 `user_id`、文件系统路径、对象存储键或远端文件 ID。
- `READ` 表示只读，`TASK` 表示启动持久化任务或更新任务进度；`WRITE` / `DELETE` 当前不会由主图放行。`TASK` 不等于知识入库授权：入库仍需用户在草稿卡片中确认。
- `ToolExecutor` 统一处理参数错误、超时和异常；不重试带副作用的工具。未预期技术异常对模型只返回通用文案，不泄露堆栈、SQL、路径或原始服务错误。
- 主图默认并发执行同一轮的多个只读工具。若同轮包含任何 `TASK` 调用，主图会拒绝该轮全部有效调用并要求拆分；总结和附件任务均不可与别的工具调用并行。
- 所有已注册工具必须显式声明权限、是否需要可信上下文、正数超时及重试策略，并有用户可见展示名。
- 工具结果送入模型前应按白名单筛选字段，限制正文体量；业务服务/API 对象可能带有工具不需要的存储定位或内部字段。

## 2. 当前注册目录

当前共注册 **16 个工具**。

### 2.1 知识库（8 个）

| 工具 | 必需参数 / 限制 | 权限、上下文与超时 | 返回结果及调用约束 |
|---|---|---|---|
| `list_knowledge_outline` | 无 | READ；需要当前用户；10 秒 | 返回分类及每类知识点的 ID、标题和完整标题，不返回正文和内部文件路径。仅在用户询问整体知识结构时调用；整理导入内容时，导入工作流会自行读取分类，不需要调用此工具。 |
| `search_knowledge_points` | `keyword`：去除首尾空白后 1–200 字符 | READ；需要当前用户；10 秒 | 最多 20 个 `{id,name,full_title}`。按名称消歧；有多个同名/近似候选时，先询问用户，不得猜选。 |
| `retrieve_knowledge` | `queries`：至少 1 项，每项 1–2000 字符；`top_k`：1–10，默认 5；`category`：可选分类 UUID | READ；需要当前用户；45 秒；调用 Embedding 服务 | 返回按相似度排序并去重的知识切片、所属知识点和分类。回答需要知识库外部支持时调用；召回片段是证据而非完整知识点，不足或冲突要如实说明。 |
| `get_knowledge_outline` | `knowledge_point_id`：知识点 UUID | READ；需要当前用户；10 秒 | 返回知识点标题及章节键、标题、层级、路径和顺序。前言键为 `preamble`。ID 应来自搜索结果或用户明确指定。 |
| `get_knowledge_content` | `knowledge_point_id` UUID；`chapter_keys`：1–12 个、每项 1–100 字符，必须来自该点目录 | READ；需要当前用户；10 秒 | 按请求顺序返回选定章节 Markdown；父章节不包含子章节。正文总输出最多 12,000 字符，超出时标记截断；不得把截断片段当作完整章节。 |
| `list_recent_knowledge_points` | `limit`：1–20，默认 10；`days`：1–365，默认 30，传 `null` 表示不限时间 | READ；需要当前用户；10 秒 | 按创建时间倒序返回知识点 ID、标题、完整标题、分类和创建/更新时间。不返回正文及内部路径。用户问最近新增、整理或导入哪些知识时使用。 |
| `compare_knowledge_points` | `knowledge_points`：2–4 个 `{knowledge_point_id, chapter_keys?}`；章节键每项 1–100 字符，最多 12 个 | READ；需要当前用户；15 秒 | 返回每个点的分类、所选章节正文及截断标记；总正文上限 12,000 字符、单点上限 6,000 字符；预算在所选知识点间均匀分配。省略章节键时比较整点；用户只提供名字时先搜索并消歧。 |
| `create_practice_questions` | `knowledge_point_ids`：1–5 个不重复 UUID；`question_count`：1–10，默认 5；`difficulty`：`easy` / `medium` / `hard`；`question_type`：`mixed` / `single_choice` / `short_answer` | READ；需要当前用户；75 秒；使用知识整理模型 | 返回临时题目、答案、解释和知识点/章节来源。正文总输入最多 16,000 字符并尽量覆盖所选知识点；校验题数、题型和来源键。仅在用户明确要求知识库出题时调用；不保存答题、成绩或掌握度。 |

### 2.2 会话附件与导入（4 个）

| 工具 | 必需参数 / 限制 | 权限、上下文与超时 | 返回结果及调用约束 |
|---|---|---|---|
| `list_import_attachments` | 可选 `filename`，最多 255 字符；可选 `source_type`（`markdown` / `image` / `pdf`）；可选 `page`（从 1 开始） | READ；需要用户和会话上下文；10 秒 | 返回附件来源消息 ID、文件名、类型、大小、时间、预览、是否可导入及原件可用性。图片/PDF 不传页码时列出全部候选；其他结果每页 20 项。先列举，目标有歧义就询问用户。 |
| `read_chat_image` | `source_message_id`：用户选定的图片来源消息 UUID | READ；需要用户及会话上下文；40 秒 | 读取所选历史图片，仅用于当前模型回答；不创建持久化图片知识。先列附件并确认唯一目标。 |
| `read_chat_pdf` | `source_message_id`：用户选定的 PDF 来源消息 UUID | READ；需要用户及会话上下文；按 PDF 配置计算 | 返回模型本轮使用的 PDF 句柄；远端句柄失效时服务可从校验过的临时原件重传。先列举 PDF 并消歧，不能让模型传入远端文件 ID。 |
| `prepare_knowledge_draft` | `source_message_id`：附件列表中已选附件的来源消息 UUID | TASK；需要用户、会话及导入工作流上下文；按导入配置计算 | 启动文档解析和草稿工作流，并通过草稿事件展示结果。不是知识库写入授权；用户还需检查草稿并确认。失败时遵循现有任务状态和原件生命周期。 |

### 2.3 会话总结（1 个）

| 工具 | 必需参数 / 限制 | 权限、上下文与超时 | 返回结果及调用约束 |
|---|---|---|---|
| `summarize_conversation` | 无 | TASK；需要当前用户/会话上下文；5 秒（工具入口只返回调度标记） | 主图专用分支用服务端固定的纯文字消息批次调用总结模型，并在成功保存后推进游标、保存提议。附件、图像块不进入总结批次。不会自动创建知识草稿；用户需点击总结卡片操作。不能与其他工具同轮调用。 |

### 2.4 用户习惯记忆（2 个）

| 工具 | 必需参数 / 限制 | 权限、上下文与超时 | 返回结果及调用约束 |
|---|---|---|---|
| `get_user_context` | 无 | READ；需要当前用户；10 秒 | 返回最多 200 条分组摘要，不读取完整记忆。仅当用户询问个性化偏好且记忆可能改变当前答案时调用；普通知识问答不要加载全部摘要。 |
| `get_user_context_category` | `category_name` 为以下枚举之一：`explanation_preference`、`content_preference`、`interaction_preference`、`learning_habit`、`agent_usage_preference` | READ；需要当前用户；10 秒 | 返回指定类别最多 60 条摘要。只在该类别偏好对当前请求确有帮助时调用；不创建或更改记忆。 |

### 2.5 Skill（1 个）

| 工具 | 必需参数 / 限制 | 权限、上下文与超时 | 返回结果及调用约束 |
|---|---|---|---|
| `load_skill` | `name`：启动时发现并注册的 Skill 名称 | READ；不需要用户上下文；5 秒 | 返回受配置目录限制的 `SKILL.md`，最多 1 MiB。仅按需加载工作指引，不把 Skill 当作用户数据查询工具。 |

## 3. 已完成的适配性处理

- 知识分类、目录和章节工具只返回模型回答所需字段，移除 `object_key` 等内部文件定位信息；不改变面向用户的 API 响应。
- 修正 `list_knowledge_outline` 的触发描述，避免附件导入前多做一次全量目录调用；修正知识搜索的返回字段描述。
- 把会写总结游标、总结提议的 `summarize_conversation` 标为 TASK；仍不需要额外授权即可总结，TASK 仅用于隔离同轮并发。
- 用户记忆工具的调用说明改为只在个性化问题需要时加载。
- 附件读取、长任务、检索、短查询和 Skill 加载设定显式超时；均不对带副作用操作重试。
- 主图拒绝 TASK 与同轮其他工具一起执行，以避免并发任务改变会话/检查点状态。
- 新增最近知识、知识点对比和练习题草案工具。练习题工具只读所选知识并生成临时输出，不持久化成绩或学习状态。
- 主工具注册集中在 `register_all_tools`；自动化测试校验注册清单与本文一致，以及每项 ToolSpec 的必要契约字段。

## 4. 新增工具设计与边界

### 最近知识：`list_recent_knowledge_points`

用于回顾最近创建的知识条目，支持 30 天默认时间窗和结果数量限制；按当前用户隔离，排序字段为创建时间。只返回标题和分类等元信息，不用它回答正文问题。

### 知识点对比：`compare_knowledge_points`

用户给定多个已确定知识点后，复用已有知识章节读取及用户范围校验；可限制到指定章节。输出总量受字符预算约束，超出部分返回明确的截断标记。该工具提供原文材料，不替代 Agent 的分析与判断。

### 知识库出题：`create_practice_questions`

仅在用户明确要求时，根据 1–5 个知识点生成含答案、解释与来源的临时练习题。题目内容要求有引用章节，服务端校验知识点 ID 与章节键确属本次读取范围。首版不保存题目、作答、评分或掌握度，也不提供交互式答题界面。

## 5. 开发者改动清单

1. 先明确工具意图、何时调用及何时禁止调用；处理目标歧义时优先询问。
2. 参数使用 `extra="forbid"` 的 Pydantic Schema，并限制长度、数量和枚举。
3. 从可信上下文授权；工具输出白名单字段，避免泄露内部对象句柄及过量正文。
4. 复用有用户范围检查的服务；明确权限、上下文、超时、重试策略及展示名称。
5. 对 TASK 检查幂等性、并发、错误状态和用户确认边界；不可将任务启动等同于最终写入授权。
6. 在 `register_all_tools` 注册，更新系统提示和本手册；添加参数、范围隔离、返回白名单、来源引用与错误安全测试。
7. 运行 `tests/unit/test_tools`、相关集成测试和 `git diff --check`。如涉及用户界面，再运行前端类型检查与构建。

## 6. 代码索引

- 工具入口/注册：`backend/app/bootstrap/agent.py`
- ToolSpec 与权限：`backend/app/tools/schemas.py`
- 注册表、执行器：`backend/app/tools/registry.py`、`backend/app/tools/executor.py`
- 主图的工具并行与权限检查：`backend/app/agent/graph.py`
- Agent 调用规范：`backend/app/agent/prompts/system.py`
- 知识库工具：`backend/app/tools/knowledge/tools.py`
- 最近知识、对比和出题：`backend/app/tools/knowledge/advanced_tools.py`
- 附件及导入工具：`backend/app/tools/knowledge/import_tools.py`
- 会话总结入口：`backend/app/tools/knowledge/summary_tools.py`
- 用户记忆：`backend/app/tools/user_memory/tools.py`
- Skill：`backend/app/tools/skills/tools.py`
