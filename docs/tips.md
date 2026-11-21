- 一次解析约 47 秒，前端 `parsing` 状态需提示预计耗时，否则像卡死
- 长文档解析耗时约一分钟，后续需要确定是 LLM 解析耗时还是 JSON 解析耗时，判断是否改修改 LLM 返回数据结构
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