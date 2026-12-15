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
- 知识点正文切分为 `knowledge_chunks`，每个分块存储 1024 维向量。
- 掌握度记在子 KP，大 KP 由子 KP 聚合
- 单用户，不做多租户
- 时间列统一 `TIMESTAMP(timezone=True)` + `lambda: datetime.now(timezone.utc)`，禁用 `datetime.utcnow`

完整字段定义见 `docs/design/data-model.md`。

## 架构

文档导入工作流生成 Markdown 草稿后等待用户审核。用户确认时，`import_knowledge` 节点创建知识点、切分 Chunk 并批量向量化，一起提交知识数据和任务完成状态。

### 写代码时注意
- `create_knowledge_point` 使用 `flush()`，由 `import_knowledge` 节点统一提交事务。
- 向量化失败时回滚本次知识数据，清理生成的文件并保留草稿，可重新确认原版本。
- Alembic autogenerate 对 pgvector 有两个坑：不生成 `import pgvector.sqlalchemy`，也不生成 `CREATE EXTENSION vector`，需手工补

## 进度

阶段一 ticket 清单与完成状态见 `阶段一.md`。