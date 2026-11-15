# KnowAgent Agent 基础架构设计

## 一、整体架构

采用 **分层架构 + LangGraph 主 Agent + Tool 统一执行体系 + 可插拔专项 Graph**。

```text
接入层
├── FastAPI
├── Session 管理
└── SSE 流式响应
        │
        ▼
Agent 编排层（LangGraph）
├── Main Agent Graph
│   ├── 统一决策
│   ├── Tool Calling
│   └── 结果整合
│
├── Review Graph（后续实现）
└── Research Graph（后续实现）
        │
        ▼
工具执行层
├── Tool Registry
└── Tool Executor
        │
        ▼
业务服务层
├── Knowledge Service
├── Memory Service
├── Review Service
└── Web Service
        │
        ▼
基础设施层
├── PostgreSQL
├── 本地结构化记忆文件
└── LLM
```

### 各层职责

| 层级 | 职责 |
|---|---|
| 接入层 | 接收请求、管理会话、流式输出回答和执行状态 |
| Agent 编排层 | 使用 LangGraph 管理 Agent 决策流程和专项工作流 |
| 工具执行层 | 工具注册、参数校验、权限检查、执行和错误处理 |
| 业务服务层 | 独立实现知识、记忆、复习、搜索等业务逻辑 |
| 基础设施层 | 数据存储、缓存、模型调用和文件持久化 |

**核心原则：LangGraph 负责流程编排，不负责实现所有业务。**

### 各组件职责边界

| 范围 | LangGraph 负责 | 项目代码负责 |
|---|---|---|
| Agent 流程 | `StateGraph`、节点、条件边、循环边和子图运行 | 节点逻辑、路由规则和业务流程 |
| State | State 合并、消息 reducer 和 Checkpoint | State 字段、字段生命周期和每轮重置 |
| Graph 会话状态 | Checkpointer、`thread_id` 对应的 State 恢复 | State 字段与生命周期 |
| 用户可见聊天历史 | 不负责业务消息存储 | PostgreSQL Agent Session/Message 表与 ConversationService |
| 流式运行 | 消息、更新和自定义事件流 | 主 Agent 输出过滤、SSE 协议和前端事件 |
| 暂停恢复 | `interrupt()` 和 `Command(resume=...)` | 确认条件、权限、过期规则和副作用幂等 |

本项目使用自定义 `StateGraph`，不直接使用高层 Agent 封装。普通 Tool 与 Graph Tool 统一经过项目的 `ToolRegistry` 和 `ToolExecutor`，由项目实现工具权限、调用次数、参数错误反馈、超时、重试和工具事件。LangGraph 负责多步骤 Graph 编排，不替代一次工具调用的业务执行器。

存储边界固定为：

- 用户可见的用户消息和 AI 最终回答：PostgreSQL Agent Message 表。
- Graph State、工具调用链和执行进度：LangGraph Checkpointer。
- 会话 ID、标题及创建/更新时间：PostgreSQL Agent Session 表；用户归属和归档留待后续业务阶段。
- 知识点、学习记录、掌握度和长期记忆：业务 Service 及业务数据存储。
- 工具执行审计：业务日志或审计表。

暂不使用 LangGraph Store 作为第二套长期记忆存储。

---

## 二、Main Agent Graph 设计

使用 LangGraph `StateGraph` 自定义编排，不直接依赖高层 Agent 创建封装。

### 2.1 主流程

```text
START
  │
  ▼
load_context
  │
  ▼
prepare_messages
  │
  ▼
agent
  │
  ▼
route_decision
  │
  ├── 有 Tool Call
  │      │
  │      ▼
  │  validate_tool_calls
  │      │
  │      ▼
  │    tools
  │      │
  │      └──────────────→ agent（循环）
  │
  └── 无 Tool Call
         │
         ▼
     post_process
         │
         ▼
        END
```

`tools` 节点统一执行普通 Tool 和 Graph Tool。

Graph Tool 执行流程：

```text
Main Agent
    ↓
Tool Calling
    ↓
Tool Executor
    ↓
识别为 Graph Tool
    ↓
调用对应专项 Graph
    ↓
获得执行结果
    ↓
包装为 ToolMessage
    ↓
返回 Main Agent
```

第一阶段不需要真正实现 Review Graph 和 Research Graph，只需要保证工具执行体系允许注册不同执行器。

### 2.2 节点职责

| 节点 | 职责 |
|---|---|
| `load_context` | 获取当前会话和用户基础信息 |
| `prepare_messages` | 组织 System Prompt 和对话消息 |
| `agent` | 调用 LLM，决定下一步行动 |
| `route_decision` | 判断工具调用或最终回答 |
| `validate_tool_calls` | 校验工具名称、参数、权限和调用次数 |
| `tools` | 统一执行普通 Tool 和 Graph Tool |
| `post_process` | 整理最终回答和引用信息 |

错误处理、重试等尽量放在 Tool Executor 或 Service 层，不为了拆节点而机械增加 Graph 节点。

---

## 三、State 设计

使用 LangGraph 的消息状态管理机制作为基础，建议采用 `MessagesState` 并扩展必要字段。

| 字段 | 用途 |
|---|---|
| `messages` | 当前 Graph 消息列表 |
| `session_id` | 当前会话标识 |
| `user_id` | 当前用户标识 |
| `user_context` | 本轮需要的用户上下文 |
| `tool_call_count` | 本轮工具调用次数 |
| `tool_results` | 必要的工具结果摘要 |
| `execution_status` | 当前执行状态 |
| `error_info` | 当前错误信息 |
| `final_response` | 最终回答 |

注意：

- Graph State 是当前执行过程中的状态。
- PostgreSQL Agent Message 表保存用户消息和 AI 最终回答，ConversationService 统一协调写入。
- LangGraph Checkpointer 通过稳定的 `thread_id` 保存 Graph State 和完整工具调用链，不作为用户历史接口的数据源。
- 历史接口只查询业务消息表，不执行 Graph，不返回 Checkpoint 内部状态。
- SSE 工具状态和流式 Token 不写入聊天消息表。
- 不把知识库正文和完整记忆文件无边界地塞进 State。
- 暂时不设计上下文压缩、摘要和自动裁剪机制。

---

## 四、Tool 系统设计

普通 Tool 和专项 Graph Tool 使用统一注册体系。

建议每个工具具有：

| 属性 | 说明 |
|---|---|
| `name` | 工具名称 |
| `description` | 提供给 LLM 的工具描述 |
| `args_schema` | 参数 Schema |
| `permission` | 只读、写入、删除 |
| `executor` | 实际执行入口 |

执行流程：

```text
LLM Tool Call
     ↓
Tool Registry
     ↓
参数与工具校验
     ↓
权限校验
     ↓
调用次数检查
     ↓
Tool Executor
     ↓
执行 Service / 专项 Graph
     ↓
ToolMessage
```

第一阶段实现：

- 工具注册机制。
- 工具参数校验。
- 基础权限元数据。
- 单轮任务最大工具调用次数限制（可配置）。
- 工具执行异常捕获。
- 临时错误重试的扩展接口。
- 关键工具执行日志。

写入确认、批量确认和完整审批流程后续实现。

---

## 五、专项 Graph 设计

专项 Graph 包装为 Tool，由主 Agent 自主选择和调用。

| 专项 Graph | 职责 |
|---|---|
| Review Graph | 复习规划、出题、评价、记录结果 |
| Research Graph | 知识研究、外部资料检索、知识关联分析 |

设计约束：

1. 每个专项 Graph 拥有独立 State。
2. 通过明确的输入参数接收主 Agent 传递的任务。
3. 通过结构化结果向主 Agent 返回执行结果。
4. 可以复用业务 Service 和底层工具能力。
5. 不直接依赖 Main Agent 的完整 State。

### 生命周期策略

- 普通 Tool：同步执行。
- 第一阶段 Graph Tool：同步执行。
- Graph Tool 默认不自动重跑整个子图，除非业务确认重跑安全且具备幂等性。
- Checkpointer 用于会话上下文和 Graph 状态保存。
- 第一阶段不开放通用未完成任务恢复；后续需要用户参与的专项 Graph，再使用 `interrupt()` 与 `Command(resume=...)` 设计明确的暂停恢复流程。

---

## 六、事件与流式响应

Agent 执行过程中产生统一事件，由 API/SSE 层转发。

| 事件 | 用途 |
|---|---|
| `agent_started` | Agent 开始处理 |
| `tool_started` | 工具开始执行 |
| `tool_completed` | 工具执行完成 |
| `subgraph_started` | 专项工作流开始 |
| `subgraph_completed` | 专项工作流完成 |
| `message_delta` | 回答文本增量 |
| `agent_completed` | Agent 完成 |
| `agent_error` | 执行失败 |

只向前端展示简要执行状态和回答，不展示内部推理、完整参数和原始工具返回。

---

## 七、代码目录建议

```text
app/
├── api/
│   └── agent.py
│
├── agent/
│   ├── graph.py
│   ├── state.py
│   ├── routing.py
│   ├── service.py
│   ├── nodes/
│   │   ├── context.py
│   │   ├── messages.py
│   │   ├── agent.py
│   │   ├── validation.py
│   │   └── response.py
│   └── workflows/
│       ├── review/
│       └── research/
│
├── tools/
│   ├── registry.py
│   ├── executor.py
│   └── schemas.py
│
├── services/
│   ├── knowledge/
│   ├── memory/
│   ├── review/
│   └── web/
│
├── llm/
│   ├── client.py
│   └── streaming.py
│
└── infrastructure/
```

这是逻辑结构，实际目录应先检查现有项目，不能为了匹配这棵树强行移动已有代码。

---

## 八、第一阶段实现顺序

1. **项目现状分析与架构确定**
   - 检查现有 API、会话管理、LLM 调用、SSE、数据库和目录结构。

2. **Agent State 与 Graph 骨架**
   - 定义 State、节点、条件边、循环边，完成主 Graph。

3. **LLM 调用封装**
   - 实现模型调用、标准 Tool Calling、流式响应。

4. **Tool Registry 与 Executor**
   - 实现注册、参数校验、执行、错误处理和调用次数限制。

5. **Graph Tool 扩展接口**
   - 支持将未来的专项 Graph 注册为 Tool，先用测试 Graph 验证。

6. **会话消息管理**
   - 接入 LangGraph Checkpointer，实现基于 `thread_id` 的多轮对话。
   - 明确每轮临时 State 重置规则。

7. **SSE 事件整合**
   - 统一转发文本增量、工具状态和执行结果。

8. **集成测试**
   - 验证普通问答、单工具、多工具、Graph Tool、多轮对话、异常处理和流式响应。

---

## 九、第一阶段明确不做的事情

| 暂不实现 | 后续阶段 |
|---|---|
| 用户习惯记忆加载 | Memory 接入 |
| 学习状态记忆 | Memory 接入 |
| RAG 检索 | Knowledge 接入 |
| Web 搜索 | Web Service 接入 |
| Review Graph | 复习模块 |
| Research Graph | 知识研究模块 |
| Graph 通用任务恢复入口 | 后续专项工作流和人工确认阶段 |
| 写入审批完整流程 | 权限与安全阶段 |
| 上下文压缩与管理 | 后续单独设计 |
| MCP 集成 | MCP 架构确定后 |

---

## 十、最终架构原则

1. **主 Agent 统一决策**：所有用户请求从 Main Agent 进入。
2. **LangGraph 负责编排**：主流程和专项流程使用自定义 StateGraph；Checkpointer 负责会话内 State 持久化。
3. **专项 Graph Tool 化**：由主 Agent 通过标准 Tool Calling 自主选择。
4. **工具统一执行**：普通 Tool 和 Graph Tool 走统一注册、校验和执行体系，LangGraph 不替代项目工具执行策略。
5. **业务逻辑独立**：Graph 调度 Service，Service 不依赖 Graph。
6. **状态彼此隔离**：主 Graph 和专项 Graph 使用独立 State。
7. **会话边界清晰**：Checkpointer 保存 Graph State；ConversationService 协调业务聊天消息表；业务数据库保存会话元数据和领域数据。
8. **事件统一输出**：Agent、Tool、Graph 的执行状态通过统一事件流反馈。
9. **渐进式扩展**：第一阶段完成通用骨架，不提前实现未讨论的业务。

**第一阶段重点：把 State、路由、Tool 执行边界、Graph Tool 接口、流式事件这五个基础设计做好。**

这样搭建出来的才是 KnowAgent 可持续扩展的 Agent 基础架构，而不是一个简单的 ReAct Demo。
