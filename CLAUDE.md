## Agent skills

### Issue tracker

Issues are tracked in GitHub Issues using the `gh` CLI. See [docs/agents/issue-tracker.md](docs/agents/issue-tracker.md).

### Triage labels

Using default five-label vocabulary for issue workflow management. See [docs/agents/triage-labels.md](docs/agents/triage-labels.md).

### Domain docs

Single-context repo: one `CONTEXT.md` at root + `docs/adr/` for architectural decisions. See [docs/agents/domain.md](docs/agents/domain.md).

## 数据模型

数据库共 8 张表：

| 表 | 用途 |
|---|---|
| `knowledge_sources` | 知识来源（Markdown / MCP / 手动补充） |
| `knowledge_points` | 知识点树 + 讲解内容（单表 + parent_id 自引用） |
| `knowledge_point_prerequisites` | 知识点前置依赖 |
| `user_knowledge_states` | 用户知识掌握状态 |
| `review_sessions` | 复习会话 |
| `review_records` | 每轮问答与评估记录 |
| `knowledge_chunks` | RAG 分块与向量 |
| `knowledge_supplements` | MCP 外部知识补充记录 |

关键约定：
- `knowledge_points` 单表自引用，`parent_id` 表示层级，`full_title` 保证同名区分
- 掌握度记在子 KP，字段名 `mastery_score NUMERIC(5,4)`，大 KP 由子 KP 聚合
- `knowledge_points.content` 是 source of truth，`knowledge_chunks` 是派生数据，可重建
- 单用户，不做多租户

完整字段定义见 `docs/design/data-model.md`。