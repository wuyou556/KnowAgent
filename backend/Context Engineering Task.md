现代 Agent 上下文管理主要包含以下机制：

| 机制 | 核心作用 |
|---|---|
| Offloading（上下文外置） | 将大型内容从模型上下文中移出，需要时再读取 |
| Compaction（上下文压缩） | 将较早的历史信息压缩成摘要 |
| Progressive Disclosure（渐进式披露） | 按需加载 Skill、工具说明和参考资料 |
| Subagents（子 Agent） | 将复杂任务放入独立上下文中执行 |
| Long-term Memory（长期记忆） | 保存跨会话仍然有价值的信息 |
| Session Log（会话日志） | 持久化完整的交互和执行历史 |
| Dynamic Context Assembly（动态上下文组装） | 每次模型调用前重新构建上下文 |
| Token Budget（Token 预算管理） | 控制不同上下文内容的 Token 占用 |





#  Offloading：上下文外置

## 常见外置对象

- 网页搜索结果
- PDF 文档正文
- 大型代码文件
- 代码执行输出
- 数据库查询结果
- 图片解析结果
- 长篇文档
- 大型工具返回结果

## 实现时需要注意

外置内容不能只保存一个临时字符串，还需要考虑：

1. 内容的持久化位置。
2. 内容的唯一标识符。
3. 内容与用户、会话、消息之间的归属关系。
4. 内容的读取权限。
5. 内容的过期和清理机制。
6. 模型如何通过工具重新获取内容。

## 在 KnowAgent 中的应用

KnowAgent 已经存在附件文件存储机制，可以将其作为外置内容管理的基础。

- 用户上传的文件正文。
- PDF 解析后的 Markdown。
- Web Search 的完整搜索结果。
- 大型工具返回结果。
- 文档导入过程中的中间产物。

Agent 消息中只保留必要的引用和摘要，避免大型正文长期占据 `State.messages`。



# 4. Compaction：上下文压缩

## 核心思想

Compaction 的目标是：

> 将较早的交互历史压缩为更短的摘要，同时保留近期消息的原始内容。

它不是简单删除历史，而是通过总结保留重要信息。


## 压缩后的上下文：

```text
System Prompt
      ↓
历史摘要
      ↓
最近的原始对话
      ↓
当前用户消息
```

## 4.3 摘要应该保留什么

不能只保留对话的大意，还应该保留对后续任务有实际价值的信息。

建议摘要包含：

### 任务背景

- 用户正在做什么。
- 当前任务的目标。
- 已经确定的需求和约束。

### 已完成工作

- 已经完成哪些步骤。
- 做过哪些重要决策。
- 已经验证哪些结果。

### 当前状态

- 当前进行到哪一步。
- 当前有哪些未完成事项。
- 是否存在阻塞问题。

### 重要技术信息

- 关键架构决策。
- 重要数据结构。
- 关键文件或资源标识符。
- 已确认的异常和限制。

### 用户偏好

- 用户明确要求遵循的工作方式。
- 用户已经确认的设计约束。
- 后续任务需要持续遵循的要求。

## 4.4 增量压缩

不应该每次压缩都从头总结全部历史。

更合理的方式是使用游标：

```text
历史消息：

Message 1
Message 2
Message 3
Message 4
Message 5
Message 6

第一次摘要：
覆盖 Message 1 ~ Message 3

第二次摘要：
读取已有摘要 + Message 4 ~ Message 6
```

摘要记录需要包含：

- 摘要内容。
- 摘要覆盖的消息范围。
- 已处理到哪条消息。
- 对应的会话标识。
- 摘要版本或更新时间。

## 工具调用轮次的完整性

压缩历史时，不能只根据消息数量进行简单切片。

例如：

```text
HumanMessage
AIMessage(tool_calls=[...])
ToolMessage
AIMessage
```

这是一组完整的工具交互。

如果只删除其中的 `ToolMessage`，却保留 `AIMessage(tool_calls=...)`，就可能产生不完整的消息序列。

因此，压缩单位应该是完整的对话轮次或完整的工具交互组。

特别注意：

**压缩 LangGraph State 不等于删除数据库中的完整消息历史。**

数据库历史应当继续保留，以支持会话回看、审计和摘要重建。

---

## KnowAgent 首版实施口径

- 聊天输入去除首尾空白后恰为 `/compact` 且没有附件时，服务端在保存聊天消息前分流。命令与结果只通过界面显示状态。
- 每次主模型调用前估算实际请求的占用，包括工具返回后的再次调用。默认达到输入预算的 80% 时触发，自动整理目标为 60%。
- 保留最近 3 个已完成轮次，正在执行的轮次额外保护。先外置更早轮次中单条超过字符阈值的文本工具结果，再将较早的完整轮次并入滚动摘要。手动触发处理所有符合条件的旧轮次。
- 工具原文与会话附件一同保存和清理。工具消息保留调用关系、预览和引用。`read_context_result` 根据当前用户与会话及引用分页回读原文。
- 摘要、版本、覆盖消息 ID 和裁剪操作写入同一次 LangGraph 检查点。摘要生成失败时保留相应原轮次。受保护内容仍超过输入上限时结束本轮并提示用户；这类失败的原轮次保留，但不会强制带入下一次请求。聊天回看和知识草稿继续读取业务消息表，后者使用自己的会话总结游标。
- 调试参数统一在 `AgentSettings` 中定义，环境变量示例见 `backend/.env.example`。修改 `.env` 后重启后端生效。

## 当前实现对应配置

- `AGENT_CONTEXT_KEEP_RECENT_TURNS=3`：最近原文保护轮数，当前轮另行保护。
- `AGENT_CONTEXT_OFFLOAD_THRESHOLD_CHARS=8000`：较早轮次单条文本工具结果的外置阈值。
- `AGENT_CONTEXT_OFFLOAD_PREVIEW_CHARS=400`、`AGENT_CONTEXT_OFFLOAD_READ_MAX_CHARS=4000`：消息预览和每页原文上限。
- `AGENT_CONTEXT_INPUT_BUDGET_TOKENS=64000`、`AGENT_CONTEXT_COMPACT_TRIGGER_RATIO=0.80`、`AGENT_CONTEXT_COMPACT_TARGET_RATIO=0.60`：输入预算、自动触发和压缩目标。
- `AGENT_CONTEXT_SUMMARY_MAX_TOKENS=1200`、`AGENT_CONTEXT_SUMMARY_TIMEOUT_SECONDS=60`、`AGENT_CONTEXT_SUMMARY_REFERENCE_LIMIT=8`：摘要长度、时间上限和直接保留的引用数。
- `AGENT_CONTEXT_IMAGE_ESTIMATE_TOKENS=4096`、`AGENT_CONTEXT_PDF_ESTIMATE_TOKENS=16000`：多模态附件保守估算值。具体值应根据实际模型、分辨率和 PDF 文档长度调优。
