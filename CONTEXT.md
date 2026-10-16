# LearnAgent Domain Context

LearnAgent 是一个面向程序员的个性化学习与知识复习 Agent 系统。

## Glossary

### 知识结构

**大知识点 (KP, Knowledge Point)**  
知识领域的顶层分类。用户 Markdown 笔记经 LLM 拆分后的第一层结构。

例：`RAG`、`Python`、`LangGraph`

**子知识点 (Sub-KP, Sub Knowledge Point)**  
可以独立学习和复习的知识单元。隶属于某个大知识点，是系统出题和评估的基本单位。

例：`RAG.Embedding`、`RAG.Reranker`、`Python.Asyncio`

唯一标识格式：`大知识点.子知识点名称`

不同大知识点下的同名子知识点是独立的（如 `RAG.Embedding` vs `DeepLearning.Embedding`）。

**讲解内容 (Content)**  
子知识点对应的详细文本内容。存储在数据库中，按需加载。复习时先注入标题，Agent 决策后再查询具体内容。

### 学习与复习

**掌握度 (Mastery Score)**  
用户对知识点的掌握程度，范围 0-1。

- 子知识点掌握度：由 Evaluator 根据用户回答评估
- 大知识点掌握度：其下所有子知识点掌握度的算术平均值

**知识状态 (Knowledge State)**  
用户对某个子知识点的学习记录。包含：
- 掌握度 (mastery_score)
- 复习次数 (review_count)
- 最近复习时间 (last_review_at)
- 薄弱点 (weak_points)

**复习上下文 (Review Context)**  
当前复习会话中注入 Prompt 的信息。包含：
- 当前复习的大知识点或子知识点
- 该大知识点下的所有子知识点标题列表（仅标题，不含内容）

Agent 根据复习上下文决定考察哪个子知识点，然后按标题查询具体内容。

**前置知识 (Prerequisites)**  
某个子知识点依赖的其他子知识点。系统检测到前置知识掌握度低时会提示用户，但允许用户选择继续。

### Agent 组件

**Review Planner**  
根据用户知识状态、复习历史、薄弱点等信息，决定下一个应该复习的子知识点。

**Question Generator**  
针对选定的子知识点生成问题。问题覆盖不同认知层次：基础概念、原理解释、对比分析、使用场景、工程实现等。

**Answer Evaluator**  
评估用户回答的 Agent 组件。输出结构化评估结果：
- 评分 (score)
- 是否正确 (correct)
- 覆盖的知识点 (covered_points)
- 遗漏的知识点 (missing_points)
- 下一步建议 (next_focus)

**Knowledge State Updater**  
根据 Evaluator 的评估结果更新用户的知识状态。使用简单可解释的更新策略。

### 知识补充

**MCP (Model Context Protocol)**  
用于联网搜索补充知识的工具。触发场景：
1. 出题前发现知识库内容不足
2. 评估用户回答时发现知识库缺失
3. 用户主动请求搜索

MCP 搜索的内容默认不写入知识库。复习结束后询问用户是否将补充内容整理后写入对应子知识点。

### 处理流水线

**知识来源 (Source)**
上传的 Markdown 文件。落本地磁盘，DB 只存 `object_key` 指针与 SHA-256 去重哈希，不存原文。

**解析草稿 (Parsed Result)**
LLM 拆分出的三层结构 JSON，暂存在 `knowledge_sources.parsed_result`。用户确认后才写入 `knowledge_points`，确认完成即置空。LLM 切分粒度常不合预期，人工确认环节是刻意保留的。

**Worker**
两个独立进程，不挂载在 FastAPI 应用上，仅通过数据库与 API 通信：

- `python -m app.worker.parse` —— 文件级，轮询 `knowledge_sources.parse_status`
- `python -m app.worker.embed` —— 知识点级，轮询 `knowledge_embedding_tasks`

拆成两个进程的原因：LLM 解析耗时几十秒，embedding 几百毫秒，混在一个轮询循环里会把向量化饿死。

队列用 PostgreSQL 轮询 + `FOR UPDATE SKIP LOCKED` 实现，不引入 Redis / Celery。任务状态持久化，worker 重启不丢；多 worker 并发安全。

## Anti-patterns

避免使用的术语：

- **"知识库问答"** - 系统不是传统 RAG 问答，而是有状态的学习 Agent
- **"课程"** - 系统不提供静态课程，而是根据用户状态动态生成学习路径
- **"题库"** - 问题由 Agent 根据上下文动态生成，而非预设题库
- **"知识图谱"** - 第一版使用标题精确匹配，不构建复杂知识图谱
