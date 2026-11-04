## Agent skills

### Issue tracker

Issues are tracked in GitHub Issues using the `gh` CLI. See [docs/agents/issue-tracker.md](docs/agents/issue-tracker.md).

### Triage labels

Using default five-label vocabulary for issue workflow management. See [docs/agents/triage-labels.md](docs/agents/triage-labels.md).

### Domain docs

Single-context repo: one `CONTEXT.md` at root + `docs/adr/` for architectural decisions. See [docs/agents/domain.md](docs/agents/domain.md).

### 关键约定：
- 你负责后端部分的实现，不可操作和修改frontend文件夹，非必要无需读取前端文件夹中内容
- `knowledge_points` 单表自引用，`parent_id` 表示层级，`full_title` 用 **`/`** 分隔完整路径并保证同名区分
- 向量直接存 `knowledge_points.embedding VECTOR(1024)`，NULL 即未向量化，无独立状态字段（`knowledge_chunks` 已废弃）
- 掌握度记在子 KP，大 KP 由子 KP 聚合
- 单用户，不做多租户
- 时间列统一 `TIMESTAMP(timezone=True)` + `lambda: datetime.now(timezone.utc)`，禁用 `datetime.utcnow`

完整字段定义见 `docs/design/data-model.md`。

## 架构

上传与解析解耦。两条独立队列，worker 是**独立进程，不挂载在 FastAPI `main` 上**，仅通过数据库通信：

- `python -m app.worker.parse` —— 文件级，轮询 `knowledge_sources.parse_status`
- `python -m app.worker.embed` —— 知识点级，轮询 `knowledge_embedding_tasks`

队列 = PostgreSQL 轮询 + `FOR UPDATE SKIP LOCKED`，不引入 Redis / Celery。

LLM 解析结果先存 `knowledge_sources.parsed_result` 草稿，**经用户确认后**才写 `knowledge_points`。

`parse_status`：`pending → parsing → awaiting_confirm → confirmed`，另有 `rejected` / `failed`。

### 写代码时注意
- `update().returning(实体)` 返回列值元组而非 ORM 实例。领取任务用 `returning(Model.id)` + `db.get()`
- 领取 source 时必须写 `parse_started_at`，否则 `reset_stale_sources` 的 `NULL < threshold` 恒为 NULL，卡死任务永不重置
- `create_knowledge_point` 用 `flush()` 不 commit，整棵树一个事务，靠 flush 拿 `kp.id` 作子节点 `parent_id`
- 失败路径先判 `retry_count`（`MAX_RETRY = 3`，定义在 `app/crud/task.py`），未超限退回 pending 而非直接终态
- Alembic autogenerate 对 pgvector 有两个坑：不生成 `import pgvector.sqlalchemy`，也不生成 `CREATE EXTENSION vector`，需手工补

## 进度

阶段一 ticket 清单与完成状态见 `阶段一.md`。