## 多用户环境与安全配置（尚需完成全链路验收）

- 必须新建空的 PostgreSQL 16 + pgvector 业务库、全新的 Checkpoint 存储及上传目录。不要将旧库或旧上传目录挂载到多用户环境。归属迁移遇到旧业务数据会中止，不会删除或认领旧数据；请保留旧环境以便回退。
- 参考 `.env.example` 分别配置 `DATABASE_URL`、`AGENT_CHECKPOINT_DATABASE_URL` 和 `UPLOAD_DIR`。业务库与 Checkpoint 可位于同一个新库，也可使用独立的新库；迁移和 Worker 必须连接同一新业务库。
- 在 `backend` 目录执行 `python -m alembic upgrade head`，然后使用 `python -m app.main` 启动；Worker 使用同一份环境配置。生产环境禁用 `DEBUG`，设置明确的 HTTPS `AUTH_ALLOWED_ORIGINS`，并由同一 HTTPS 来源提供前端和 `/api`。
- `AUTH_TRUSTED_PROXY_IPS` 默认为空，只在确有反向代理时填写可信代理 IP；请确保启动 ASGI 服务时将此值传给 Uvicorn 的 `forwarded_allow_ips`，且代理会覆盖不可信客户端的转发头。不要信任所有代理，否则限流中的客户端地址可被伪造。
- 注册与登录基于数据库中的 15 分钟滚动计数限制请求；定期运行 `python -m scripts.cleanup_auth` 清理过期限流记录及无效会话。用户目前无法自助找回密码或删除账号。
- 开放公网注册前还需确定上传和模型调用的成本、配额、监控及运维策略；当前实现尚未完成全部验收，不应作为已验收版本部署。

# LearnAgent 后端

## 快速开始

### 1. 创建虚拟环境

```bash
cd backend
python -m venv venv
```

### 2. 激活虚拟环境

Windows:
```bash
venv\Scripts\activate
```

Linux/Mac:
```bash
source venv/bin/activate
```

### 3. 安装依赖

```bash
pip install -r requirements.txt
```

### 4. 启动数据库

在项目根目录执行：
```bash
docker-compose up -d
```

### 5. 初始化数据库

```bash
# 创建初始迁移
alembic revision --autogenerate -m "Initial schema"

# 执行迁移
alembic upgrade head
```

### 6. 启动开发服务器

```bash
python -m app.main
```

访问：
- API: http://localhost:8000
- 健康检查: http://localhost:8000/health
- Swagger 文档: http://localhost:8000/docs

## 数据库管理

### 查看数据库迁移历史
```bash
alembic history
```

### 回滚迁移
```bash
alembic downgrade -1  # 回滚一个版本
```

### 重置数据库
```bash
alembic downgrade base  # 回滚到初始状态
alembic upgrade head    # 重新应用所有迁移
```

## 数据库表结构

### 核心表
- `knowledge_sources`: 知识来源
- `knowledge_points`: 知识点（三层树）
- `knowledge_point_prerequisites`: 知识点前置依赖

### 用户状态表

### 复习相关表

### RAG 相关表
- `knowledge_chunks`: 文档分块与向量


## Agent PostgreSQL Checkpointer

Agent 使用 PostgreSQL Checkpointer 保存 Graph State、工具调用链和执行进度。用户可见的聊天历史另存于 `agent_sessions` / `agent_messages` 业务表，由 ConversationService 协调；历史接口不读取 Checkpointer。应用启动时连接 Checkpointer、执行一次 `setup()`，再构建共享 Graph；关闭时释放连接。数据库初始化失败会阻止应用启动，不回退到内存模式。

在 `backend/.env` 中配置（可参考 `.env.example`）：

```dotenv
AGENT_CHECKPOINT_DATABASE_URL=postgresql://knowagent:knowagent123@localhost:5432/knowagent_multi
AGENT_CHECKPOINT_CONNECT_TIMEOUT=5
```

这里使用 psycopg 的 PostgreSQL URI，不能直接填写 SQLAlchemy 的 `postgresql+psycopg://` 地址。Checkpointer 可以使用与业务表相同的数据库，也可以使用单独的数据库。运行账号需要能够创建 Checkpointer 的表和索引。

先在项目根目录启动 `docker compose up -d postgres`，在 `backend` 目录安装 `requirements.txt`，然后执行 `python -m app.main`。Windows 的 psycopg 异步连接需要 Selector 事件循环，该入口已经配置；不要在应用启动后再尝试切换事件循环。

- 应用启动后通过 `app.state.agent_graph` 复用同一个 Graph。
- `app.state.agent_checkpointer` 持有当前应用生命周期内的 Checkpointer。
- `stream_agent` 每轮只提交当前用户消息，经过鉴权的用户 ID 和会话 ID 共同构造 `thread_id`。
- Checkpointer 使用 `from_conn_string` 管理异步连接，连接参数由官方实现配置；本阶段采用单连接，不另外建立连接池。
- Checkpoint 表由 Checkpointer 的 `setup()` 管理，不加入业务 ORM，也不由业务 Alembic 迁移管理。
- 序列化只允许框架默认安全类型，禁用 pickle 回退。后续如需持久化自定义类型，应单独审查并明确添加允许项。
- Agent 会话创建路由为 `POST /api/v1/agent/sessions`；Chat 路由为 `POST /api/v1/agent/chat`，请求体为 `session_id`、`turn_id` 和 `message`，响应为 `text/event-stream`。
- 会话标题、时间字段和用户归属位于 Agent 会话业务表；归档和删除接口留待后续实现。不使用 LangGraph Store 作为长期记忆库。

执行本课测试：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_checkpointer.py tests/test_checkpoint_postgres.py -q -p no:cacheprovider
```

`test_checkpointer.py` 不连接外部服务；`test_checkpoint_postgres.py` 连接配置的 PostgreSQL，每条需要建表的用例创建随机临时 schema，并在结束时仅删除该 schema。测试使用假模型，不发送真实 LLM 请求。可用 `-m "not postgres"` 排除此标记的 Checkpointer 集成测试；其他原有数据库测试未使用该标记，仍需要数据库。


## Agent Chat API

`POST /api/v1/agent/chat` 接收：

```json
{"session_id": "后端创建接口返回的 UUID", "turn_id": "本次发送的 UUID", "message": "你好"}
```

先通过 `POST /api/v1/agent/sessions` 创建会话。Chat 每次新发送生成 UUID `turn_id`；同轮重试复用该值。成功时返回 SSE，事件包括 `agent_started`、`message_delta`、`tool_started`、`tool_completed`、`agent_completed` 和 `agent_error`。工具事件不包含参数或原始结果。`message` 不能为空白字符串，最多 8000 个字符。

Agent Graph 尚未初始化时返回 `503` 和统一错误体；请求校验失败时返回 `422`。客户端断开连接时，流会关闭上游 Agent 生成器，不再伪造 `agent_completed`。

前端接入的完整请求、SSE 事件、错误和会话限制说明见 [API_AGENT_CHAT.md](API_AGENT_CHAT.md)。

会话历史读取接口的契约见 [API_AGENT_HISTORY.md](API_AGENT_HISTORY.md)。历史消息来自 PostgreSQL Agent 消息表，不读取 Checkpointer。

会话列表接口说明见 [API_AGENT_SESSION_LIST.md](API_AGENT_SESSION_LIST.md)。

## 系统 Skill

系统 Skill 放在 `backend/skills/<名称>/SKILL.md`，元数据格式见 `backend/skills/README.md`。启动时读取名称与描述，正文由 Agent 通过工具按需激活；跨轮保留激活状态，任务切换由 Agent 停用。文件更新后，已加载的会话继续使用原版本，新会话首次加载时读取新版本。

`SKILLS_DIR` 配置定义目录，`SKILLS_SNAPSHOT_DIR` 配置按内容摘要保存的服务端快照目录。多进程或多机器部署必须为所有实例提供同一持久化共享目录，并与 Checkpoint 一起备份；Checkpoint 只保存名称和摘要。缺失或损坏的快照会导致使用该版本的会话无法继续，不能静默改用新版。当前没有自动清理快照的机制，不能随意删除仍被 Checkpoint 引用的快照。系统 Skill 应只由可信管理员维护。
