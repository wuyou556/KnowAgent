# Agent Chat API 契约

本文是前端接入 Agent 聊天功能的当前接口契约。以 `backend/app/api/v1/chat.py` 和 `backend/app/schemas/chat.py` 的实际实现为准。

## 1. 范围与现状

- 接口前缀：`/api/v1`
- 聊天接口：`POST /api/v1/agent/chat`
- 响应形式：Server-Sent Events（SSE），`Content-Type: text/event-stream`
- 会话上下文：后端将 `session_id` 映射为 LangGraph 的 `thread_id`；相同 ID 会延续已有对话上下文。
- 认证与会话归属：**当前未实现**。前端应为每个新会话生成稳定、不可预测的 UUID；不要把用户 ID、手机号等敏感信息直接作为 `session_id`。
- 会话列表、会话标题、归档、删除：**当前未实现**。会话历史读取接口已完成契约设计但尚未实现，见 [API_AGENT_HISTORY.md](API_AGENT_HISTORY.md)。
- 写入确认、取消正在运行任务、恢复失败任务：**当前未实现**。

## 2. 请求

```http
POST /api/v1/agent/chat
Content-Type: application/json
Accept: text/event-stream
```

```json
{
  "session_id": "0f1c7b3e-5a20-4b27-8fc3-0d1d013ae75c",
  "message": "帮我解释 Python 的作用域"
}
```

| 字段 | 类型 | 必填 | 约束 | 说明 |
|---|---|---:|---|---|
| `session_id` | string | 是 | 1-255 字符，不能仅由空白组成 | 会话标识；相同 ID 续接同一会话 |
| `message` | string | 是 | 1-8000 字符，不能仅由空白组成 | 当前用户输入 |

后端按原样保留消息文本；前端可自行修剪展示文本，但不应把空白文本发送到接口。

## 3. 为什么不能用 EventSource

浏览器原生 `EventSource` 只能发起 `GET` 请求，而当前接口要求 JSON `POST`。前端必须使用 `fetch()` 读取 `ReadableStream`，或使用支持 POST 的 SSE 客户端库。

请求成功只表示 SSE 连接已建立；Agent 运行是否成功以流中的终态事件为准。

## 4. SSE 帧格式

服务端逐条输出标准 SSE 帧：

```text
event: message_delta
data: {"content":"Python "}

```

每条事件都包含 `event:` 和一行 JSON `data:`，两条事件之间以空行分隔。前端应按 SSE 规范处理任意网络分块，不能假定一次 `reader.read()` 恰好得到一条完整事件。

服务端会设置：

```http
Content-Type: text/event-stream; charset=utf-8
Cache-Control: no-cache
X-Accel-Buffering: no
```

## 5. 事件契约

### `agent_started`

表示后端已经开始处理本轮请求。

```json
{}
```

### `message_delta`

主 Agent 输出的文本增量。

```json
{
  "content": "作用域是变量可以被访问的范围。"
}
```

前端应按到达顺序追加 `content`，不要用后一个增量覆盖前一个增量。工具调用轮次不会产生空文本增量。

### `tool_started`

表示某个已获批准的工具开始执行。

```json
{
  "tool": "检索知识库",
  "call_id": "call_abc123"
}
```

| 字段 | 说明 |
|---|---|
| `tool` | 面向用户展示的工具名称 |
| `call_id` | 本轮工具调用唯一标识，可与完成事件配对 |

### `tool_completed`

表示该工具执行完成。

```json
{
  "tool": "检索知识库",
  "call_id": "call_abc123",
  "ok": true
}
```

| 字段 | 说明 |
|---|---|
| `tool` | 与 `tool_started.tool` 相同 |
| `call_id` | 与对应 `tool_started.call_id` 相同 |
| `ok` | `true` 表示工具成功；`false` 表示工具执行失败 |

工具参数、工具原始结果和工具错误详情不会发送给前端。被校验拒绝的工具调用不会产生 `tool_started` 或 `tool_completed`。

### `agent_completed`

本轮成功结束的唯一成功终态事件。

```json
{
  "final_response": "Python 的作用域决定变量在代码中的可访问范围。"
}
```

`final_response` 应与本轮收到的全部 `message_delta.content` 拼接结果一致。收到此事件后，前端应将本轮助手消息标记为完成，并关闭该请求对应的加载状态。

### `agent_error`

Agent 或 SSE 流在无法正常完成时的失败终态事件。

```json
{
  "code": "AGENT_ERROR",
  "message": "Agent 执行失败，请稍后重试"
}
```

目前可能出现的公开错误码：

| `code` | 含义 |
|---|---|
| `AGENT_ERROR` | Agent、LLM 或 Graph 执行失败；内部原因只记录在后端日志 |
| `STREAM_ERROR` | SSE 转发本身发生未预期错误 |

收到 `agent_error` 后，本轮不会再收到 `agent_completed`。前端应保留已经收到的文本和工具状态，将该助手消息标记为失败，并提供“重新发送”或“重试”交互；当前没有专用恢复接口。

## 6. 常见事件顺序

### 纯文本回答

```text
agent_started
message_delta ...
message_delta ...
agent_completed
```

### 工具调用后回答

```text
agent_started
tool_started
tool_completed
message_delta ...
agent_completed
```

一轮可包含多个工具调用；工具事件的 `call_id` 用于前端配对。工具完成顺序不应作为最终回答文本顺序的依据。

### 工具失败但 Agent 仍能回答

```text
agent_started
tool_started
tool_completed (ok=false)
message_delta ...
agent_completed
```

这仍是成功完成的会话轮次。工具失败的具体原因只会返回给 Agent，不会作为 SSE 详情公开。

### Agent 运行失败

```text
agent_started
agent_error
```

## 7. HTTP 错误

在 SSE 连接建立前发生的错误以普通 JSON 返回，不会返回 SSE。

### 请求校验失败：`422 Unprocessable Entity`

例如缺少字段、空白 `session_id`、空白 `message`、或 `message` 超过 8000 字符。响应采用 FastAPI 默认校验格式：

```json
{
  "detail": [
    {
      "type": "string_too_long",
      "loc": ["body", "message"],
      "msg": "String should have at most 8000 characters",
      "input": "...",
      "ctx": {"max_length": 8000}
    }
  ]
}
```

前端应针对 `422` 显示本地输入错误，不要把它当成聊天消息流错误。

### Agent 未初始化：`503 Service Unavailable`

```json
{
  "success": false,
  "error_code": "AGENT_UNAVAILABLE",
  "message": "Agent Graph 尚未初始化，请稍后重试"
}
```

该错误通常发生在服务启动失败或 Agent 运行资源尚未就绪时；前端可提示用户稍后重试。

## 8. 前端接入示例

下面示例使用浏览器原生 `fetch`。示例的 SSE 解析器只处理当前服务端每个事件一行 `data:` 的格式；若以后后端支持多行 SSE data，应改用完整 SSE 解析库。

```ts
type AgentEvent =
  | { type: "agent_started"; data: Record<string, never> }
  | { type: "message_delta"; data: { content: string } }
  | { type: "tool_started"; data: { tool: string; call_id: string } }
  | { type: "tool_completed"; data: { tool: string; call_id: string; ok: boolean } }
  | { type: "agent_completed"; data: { final_response: string } }
  | { type: "agent_error"; data: { code: "AGENT_ERROR" | "STREAM_ERROR"; message: string } };

export async function streamAgentChat(
  baseUrl: string,
  sessionId: string,
  message: string,
  onEvent: (event: AgentEvent) => void,
  signal?: AbortSignal,
) {
  const response = await fetch(`${baseUrl}/api/v1/agent/chat`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify({ session_id: sessionId, message }),
    signal,
  });

  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new Error(error?.message ?? `请求失败：${response.status}`);
  }
  if (!response.body) throw new Error("服务端未返回事件流");

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.split("\\n\\n");
    buffer = frames.pop() ?? "";

    for (const frame of frames) {
      const event = frame.match(/^event: (.+)$/m)?.[1];
      const data = frame.match(/^data: (.+)$/m)?.[1];
      if (!event || !data) continue;
      onEvent({ type: event, data: JSON.parse(data) } as AgentEvent);
    }
  }
}
```

取消当前请求时，对传入 `fetch` 的 `AbortController` 调用 `abort()` 即可。后端会关闭该 SSE 流；当前没有“取消后恢复同一任务”的能力。

## 9. 前端状态建议

一轮请求至少维护以下状态：

| 状态 | 触发事件 |
|---|---|
| 新建空助手消息，显示加载中 | 发起请求或收到 `agent_started` |
| 追加助手文本 | `message_delta` |
| 显示工具进行中 | `tool_started` |
| 更新工具完成状态 | `tool_completed` |
| 标记回答完成 | `agent_completed` |
| 标记回答失败，保留已接收内容 | `agent_error` 或请求级异常 |

不要将 `tool_completed.ok=false` 直接视为整轮失败：Agent 仍可能使用已有信息给出 `agent_completed`。

## 10. 当前限制

- 同一 `session_id` 的并发请求顺序尚未定义；前端应在同一会话中等待上一轮流结束后再发送下一轮。
- 当前没有鉴权和会话归属校验，不能把该接口当作多用户生产会话隔离方案。
- 会话历史读取接口尚未实现；前端可先按 [API_AGENT_HISTORY.md](API_AGENT_HISTORY.md) 开发，后端实现前刷新后无法通过 API 拉取历史展示数据。
- 当前没有引用、卡片、结构化答案或 Markdown 专用字段；最终回答为纯字符串，前端的 Markdown 渲染策略需自行确定。
- 当前不返回工具参数、工具原始结果、内部异常细节或模型推理内容。
