- 现工具调用到上限直接强制结束回答问题，后续改为用户确认后继续执行
- checkpoint目前为单连接，只持有一个数据库链接，请求串行排队，后期需要扩展
- 先版本token计算不精确，后期换qwen专用的计算工具
- 同步工具超时后，其线程可能仍在运行；未来对写操作开启重试前，需要先确认幂等性。
- 现异常均包装为toolresult，后期需进行区分处理
- 数据库索引优化，向量列需要索引
- skills里面rag部分要进行query拆分扩写
- 新增节点，对笔记内容进行多方合适，处理tool result
- [`backend/app/agent/service.py`](/D:/StudyProject/KnowAgent/backend/app/agent/service.py) 在 Agent 执行异常时会将 str(e) 写入 agent_error 事件。System Prompt 无法约束这条后端错误通道
- state 里 error_info 无调用
- URL、图片、PDF 等其他输入类型。
- 多附件前端上传和批量导入。
- 自然语言修改草稿。
- 完善任务状态查询和前端取消、重试按钮。


- 系统消息组织问题，需重新架构


```

## 后期优化：Agent 执行与 SSE 连接解耦

**优先级：** 后期优化

**当前问题：**

目前主 Agent 的执行生命周期与 SSE HTTP 请求绑定：

- 前端 `AgentView` 卸载时调用 `chatController.abort()`。
- SSE 请求取消后，后端可能停止消费并中断 LangGraph 执行。
- 如果中断发生在 AIMessage 已保存、ToolMessage 尚未写入时，可能留下不完整的工具调用历史。
- 同会话下一轮请求可能因不完整的 Checkpoint 触发模型 API 400 错误。
- 工具可能在 Agent 中断后继续执行，造成业务副作用与 Agent 状态不一致。

**后期改进目标：**

将 Agent 任务执行生命周期与 SSE 连接生命周期解耦。

预期架构：

```text
用户发送消息
    ↓
创建 Agent 执行任务
    ↓
服务端独立执行 LangGraph
    ↓
持久化执行状态与事件
    ↓
SSE 负责事件推送
    ↓
页面离开不影响 Agent 执行
    ↓
用户返回后恢复任务状态与事件
```

**待实现内容：**

1. Agent 执行任务独立于 SSE 请求运行。
2. SSE 断开只停止事件推送，不主动取消 Agent 执行。
3. 支持页面切换、刷新、重新进入后的任务状态恢复。
4. 设计事件持久化与断线重连机制，避免遗漏执行结果。
5. 处理工具执行成功但 ToolMessage 未持久化等异常情况，保证工具调用历史一致性。
6. 结合任务状态、Checkpoint 和工具幂等机制，处理异常中断与重复执行。

**实施边界：**

- 当前阶段不立即实施。
- 优先考虑基于现有 FastAPI + LangGraph 架构改造。
- 暂不引入 Celery 或独立 Worker。
- 后续如果需要跨进程、服务重启后的任务恢复，再评估持久化任务队列或独立 Worker。

**关联问题：**

- 主 Agent Checkpoint 不完整导致工具调用协议错误。
- 同一 session 并发执行冲突。
- 文档整理工作流超时与中断。
- SSE 断连后草稿仍可能继续入库。

```