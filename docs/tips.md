- 后续可加心跳机制，缩短判定为僵尸任务的时间
- worker 多次失败需要抛出警报，终端运行，后续补上
- `/result` 在 `parsed_result` 为 `None` 时返回 `null`，不如返回 409 明确告知"解析未完成"
- `app/database.py` 的 `echo=settings.DEBUG` 开着时 SQL 日志会淹掉 worker 自己的日志，且因 `basicConfig` 的 handler 与 SQLAlchemy 默认 handler 叠加而每条打两遍。调试完记得关 `DEBUG`，或在 worker 里把 `sqlalchemy.engine` 日志级别压到 WARNING
- embed worker 的 `except KnowAgentError` 分支目前是防御性的——`embeddings_batch` 抛的是裸异常（OpenAI SDK / ValueError），没包成 `KnowAgentError`，实际基本只走 `except Exception` 保守重试。要更精细的日志分级，得给 `embeddings_batch` 也包一层 retryable 异常
- `run_worker` 把 stale 超时写死成 40 分钟，对几十秒一条的 embed 太松
- `full_title` 全局 UNIQUE，L1 的 `full_title` 就是它自己的 `title`，两个不同文件拆出同名 L1 会在 confirm 时撞 UNIQUE。后续要么接受「L1 标题全局唯一」，要么 L1 的 `full_title` 也带 source 标识
- 现工具调用到上限直接强制结束回答问题，后续改为用户确认后继续执行
- checkpoint目前为单连接，只持有一个数据库链接，请求串行排队，后期需要扩展
- list_agent_messages完成，后期优化可以给数据库加个索引Index(
                                                            "ix_agent_messages_session_created_id",
                                                            "session_id",
                                                            "created_at",
                                                            "id"
                                                        )
- 先版本token计算不精确，后期换qwen专用的计算工具
- 同步工具超时后，其线程可能仍在运行；未来对写操作开启重试前，需要先确认幂等性。
- 现异常均包装为toolresult，后期需进行区分处理
- 数据库索引优化，向量列需要索引
- skills里面rag部分要进行query拆分扩写
- 新增节点，对笔记内容进行多方合适，处理tool result
- [`backend/app/agent/service.py`](/D:/StudyProject/KnowAgent/backend/app/agent/service.py) 在 Agent 执行异常时会将 str(e) 写入 agent_error 事件。System Prompt 无法约束这条后端错误通道
- state 里 error_info 无调用

- Markdown 导入处理模块

```text

A. 结构解析层
- 使用 markdown-it-py。
- 提取标题、层级、行号。
- 保留原始 Markdown。

B. 结构组织层
- 构建标题树。
- 支持缺失父级标题。
- 正确处理前言和无标题正文。
- 不丢失原始内容。

C. 切分层
- 支持 H1/H2/H3 等层级配置。
- 根据选定层级生成知识点。
- 自动生成父级路径。
- 保留每个知识点的原始 Markdown 内容。

D. 后续知识处理层
- 由 LLM 负责知识点分类、命名或结构优化。
- 不让 LLM 负责基础 Markdown 语法解析。

4. 一个我认为很重要的设计决定
我建议你把下面两个概念彻底分开：
- 文档结构层级：Markdown 中的 H1、H2、H3。
- KnowAgent 知识层级：大知识点、子知识点、细分知识点。
两者不应该强制一一对应。

例如，用户的 Markdown 可能只有 H2 和 H3，但经过知识分类后，仍然可以形成你需要的三级知识结构。

这样以后你支持 PDF 转 Markdown、Word 导入、网页内容导入时，也不需要重新设计知识切分逻辑。

我的最终建议：保留你现在的 H2 切分作为默认策略，但把底层实现升级成通用解析器 + 标题树 + 可配置切分器。

不建议一开始就引入 LLM 自动决定切分边界。先把确定性的结构解析做好，再让 LLM 处理语义层面的事情。
```
