# Agent 会话历史接口契约（待实现）

> **状态：待后端实现。** 本文用于前端提前开发接口调用和页面状态。当前服务尚未注册该路由；在后端实现、测试通过前，调用此地址会得到 `404`。

本文定义的接口只读取 LangGraph Checkpointer 中某一会话的最新消息状态，不新增聊天消息业务表。

## 1. 接口概览

```http
GET /api/v1/agent/sessions/{session_id}/messages
Accept: application/json
```

示例：

```text
GET /api/v1/agent/sessions/0f1c7b3e-5a20-4b27-8fc3-0d1d013ae75c/messages
```

| 项目 | 约定 |
|---|---|
| 用途 | 在进入聊天页面或刷新页面后，加载指定会话的可展示历史消息 |
| 数据来源 | 该 `session_id` 对应的 LangGraph Checkpointer 最新 State |
| 排序 | 按消息发生顺序，最早消息在前 |
| 分页 | 第一版不支持；返回当前会话全部可展示历史消息 |
| 鉴权与归属校验 | 当前尚未实现；后续接入鉴权时不改变成功响应结构 |

前端应对路径参数使用 `encodeURIComponent(sessionId)` 编码。

## 2. 路径参数

| 参数 | 类型 | 必填 | 约束 | 说明 |
|---|---|---:|---|---|
| `session_id` | string | 是 | 1-255 字符，不能仅由空白组成 | 与 `POST /api/v1/agent/chat` 使用同一个会话标识 |

`session_id` 没有独立的会话表。前端创建新会话时应生成稳定、不可预测的 UUID；不要使用用户 ID、手机号或其他敏感标识。

## 3. 成功响应

### `200 OK`

```json
{
  "session_id": "0f1c7b3e-5a20-4b27-8fc3-0d1d013ae75c",
  "messages": [
    { "role": "user", "content": "帮我解释 Python 的作用域" },
    { "role": "assistant", "content": "作用域决定变量在代码中的可访问范围。" },
    { "role": "user", "content": "再举一个例子" },
    { "role": "assistant", "content": "例如，函数内部定义的局部变量不能在函数外直接访问。" }
  ]
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `session_id` | string | 与请求路径中的值相同 |
| `messages` | array | 可展示历史消息，按发生顺序排列；无历史时为空数组 |
| `messages[].role` | `"user" \| "assistant"` | 消息角色 |
| `messages[].content` | string | 用户原始输入或最终助手回答 |

第一版不返回 `message_id`、时间戳、会话标题、Markdown AST、引用、工具执行记录或附件信息。前端渲染列表时可以使用数组下标作为临时 key；后续增加稳定消息 ID 时会以新增字段方式扩展，不改变现有字段。

## 4. 消息过滤规则

Checkpointer 保存的原始 State 包含 Agent 运行消息，不能直接透出给前端。实现必须按以下规则生成 `messages`：

| Checkpointer 原始消息 | 是否返回 | 映射结果 |
|---|---:|---|
| `HumanMessage` | 是 | `{ "role": "user", "content": ... }` |
| 无 `tool_calls` 且内容非空的最终 `AIMessage` | 是 | `{ "role": "assistant", "content": ... }` |
| 带 `tool_calls` 的 `AIMessage` | 否 | 内部工具调度消息 |
| `ToolMessage` | 否 | 工具结果或拒绝原因 |
| `SystemMessage` | 否 | 系统提示词 |
| 空内容的 AI 消息 | 否 | 无可展示回答 |

因此，历史接口不会泄露工具参数、工具原始返回内容、被拒绝工具调用原因细节、模型内部中间消息或推理内容、System Prompt。

如果上一轮在最终助手回答前异常中断，历史中可以保留该轮 `user` 消息，但不会伪造一条 `assistant` 消息。

## 5. 空会话与错误响应

### 尚无 Checkpoint：`200 OK`

未知或从未发送过消息的 `session_id` 不返回 `404`。因为第一版没有独立会话资源表，后端无法区分“新会话”和“已不存在的会话”。

```json
{ "session_id": "new-session-id", "messages": [] }
```

前端应将空数组视为新会话，不显示“会话不存在”错误。

### 路径参数校验失败：`422 Unprocessable Entity`

例如路径参数为空白或超过 255 字符。响应采用 FastAPI 默认校验格式；前端应视为本地输入错误。

### Checkpointer 未初始化：`503 Service Unavailable`

```json
{
  "success": false,
  "error_code": "AGENT_HISTORY_UNAVAILABLE",
  "message": "Agent 会话历史暂不可用，请稍后重试"
}
```

前端应提示用户稍后重试，不应清空本地已展示的历史。

## 6. 前端调用示例

```ts
export type AgentHistoryMessage = {
  role: "user" | "assistant";
  content: string;
};

export type AgentHistoryResponse = {
  session_id: string;
  messages: AgentHistoryMessage[];
};

export async function getAgentHistory(
  baseUrl: string,
  sessionId: string,
  signal?: AbortSignal,
): Promise<AgentHistoryResponse> {
  const response = await fetch(
    `${baseUrl}/api/v1/agent/sessions/${encodeURIComponent(sessionId)}/messages`,
    { method: "GET", headers: { Accept: "application/json" }, signal },
  );

  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(body?.message ?? `加载会话历史失败：${response.status}`);
  }
  return body as AgentHistoryResponse;
}
```

## 7. 与聊天接口的配合

```text
生成或读取 session_id
        ↓
GET 会话历史接口
        ↓
按 messages 顺序渲染历史
        ↓
用户发送消息时调用 POST /api/v1/agent/chat
        ↓
按 SSE 事件在当前列表末尾追加本轮状态和回答
```

完成 `agent_completed` 后，不需要再次请求历史接口；当前页面已有完整最终回答。刷新页面或重新进入会话时，再使用历史接口恢复展示。

同一 `session_id` 的并发发送顺序尚未定义。前端应在当前 SSE 收到 `agent_completed` 或 `agent_error` 后，才允许向同一会话发送下一条消息。

## 8. 当前限制

- 没有会话列表和标题接口，前端无法通过后端枚举历史会话。
- 没有删除、归档、重命名会话接口。
- 没有用户鉴权和会话归属验证；不能将该接口作为生产级多用户会话隔离方案。
- 没有分页、时间范围查询、关键词搜索或历史裁剪。
- 没有工具运行历史回放；历史页只展示用户与最终助手文本。
