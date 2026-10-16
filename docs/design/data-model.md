# 数据模型

与 `backend/app/models/` 保持同步。基线迁移：`8bb9fe69bac8`（单一 initial_schema）。

## 表总览

| 表名 | 用途 |
|---|---|
| `knowledge_sources` | 知识来源 + 解析状态机（文件级队列） |
| `knowledge_points` | 三层知识点树 + 讲解内容 + 向量 |
| `knowledge_embedding_tasks` | 向量化任务（知识点级队列） |
| `knowledge_point_prerequisites` | 知识点前置依赖 |
| `user_knowledge_states` | 用户知识掌握状态 |
| `review_sessions` | 复习会话 |
| `review_records` | 每轮复习问答与评估记录 |
| `knowledge_supplements` | MCP 外部知识补充记录 |

> `knowledge_chunks` 已废弃：向量直接存在 `knowledge_points.embedding`，不再单独分块。

## knowledge_sources

| 字段 | 类型 | 约束 |
|---|---|---|
| id | UUID | PK |
| name | VARCHAR(255) | NOT NULL，原始文件名 |
| source_type | VARCHAR(30) | NOT NULL，markdown / mcp / manual |
| content_hash | VARCHAR(64) | UNIQUE, NOT NULL，SHA-256 去重 |
| object_key | VARCHAR(500) | NOT NULL，`YYYY/MM/DD/<hash>_<6位随机>.md` |
| file_size | INTEGER | NOT NULL |
| parse_status | VARCHAR(20) | NOT NULL，见状态机 |
| retry_count | SMALLINT | NOT NULL DEFAULT 0 |
| parse_error | TEXT | NULL |
| parsed_result | JSONB | NULL，LLM 拆分草稿，确认入库后置空 |
| parse_started_at | TIMESTAMPTZ | NULL，领取时写入，超时重置依赖此列 |
| created_at / updated_at | TIMESTAMPTZ | NOT NULL |

索引：`idx_source_parse_status (parse_status, created_at)`

### parse_status 状态机

```
pending ──领取──> parsing ──解析成功──> awaiting_confirm ──用户确认──> confirmed
   ^                  │                        │
   └──失败/超时重试────┘                        └──用户驳回──> rejected
      (retry_count < 3)
                      └──retry_count >= 3──> failed
```

## knowledge_points

| 字段 | 类型 | 约束 |
|---|---|---|
| id | UUID | PK |
| source_id | UUID | FK → knowledge_sources, CASCADE, NOT NULL |
| parent_id | UUID | FK → knowledge_points, CASCADE, NULL（自引用） |
| title | VARCHAR(200) | NOT NULL |
| full_title | VARCHAR(500) | UNIQUE, NOT NULL，`/` 分隔的完整路径 |
| level | SMALLINT | NOT NULL，1=大 / 2=子 / 3=讲解内容 |
| content | TEXT | NULL，仅 level=3 有值 |
| embedding | VECTOR(1024) | NULL，NULL 表示未向量化 |
| created_at / updated_at | TIMESTAMPTZ | NOT NULL |

`full_title` 示例：`Python列表/列表创建/append方法`

## knowledge_embedding_tasks

| 字段 | 类型 | 约束 |
|---|---|---|
| id | UUID | PK |
| knowledge_point_id | UUID | FK → knowledge_points, CASCADE, NOT NULL |
| status | VARCHAR(20) | NOT NULL，pending_embedding / embedding / completed / failed |
| error | TEXT | NULL |
| retry_count | SMALLINT | NOT NULL DEFAULT 0 |
| created_at | TIMESTAMPTZ | NOT NULL |
| started_at / completed_at | TIMESTAMPTZ | NULL |

索引：`idx_embed_task_pending (status, created_at)`

## knowledge_point_prerequisites

| 字段 | 类型 | 约束 |
|---|---|---|
| knowledge_point_id | UUID | PK, FK |
| prerequisite_id | UUID | PK, FK |
| created_at | TIMESTAMPTZ | NOT NULL |

CHECK `no_self_reference`：`knowledge_point_id != prerequisite_id`

## user_knowledge_states

| 字段 | 类型 | 约束 |
|---|---|---|
| knowledge_point_id | UUID | PK, FK |
| mastery_level | SMALLINT | NOT NULL DEFAULT 0 |
| last_reviewed_at / next_review_at | TIMESTAMPTZ | NULL |
| review_count / correct_count / wrong_count | INTEGER | NOT NULL DEFAULT 0 |
| weak_points | JSONB | NULL |
| updated_at | TIMESTAMPTZ | NOT NULL |

## review_sessions

| 字段 | 类型 | 约束 |
|---|---|---|
| id | UUID | PK |
| knowledge_point_id | UUID | FK, CASCADE, NOT NULL |
| current_knowledge_point_id | UUID | FK, SET NULL, NULL |
| status | VARCHAR(20) | NOT NULL，in_progress / completed / abandoned |
| started_at | TIMESTAMPTZ | NOT NULL |
| ended_at | TIMESTAMPTZ | NULL |
| created_at / updated_at | TIMESTAMPTZ | NOT NULL |

## review_records

| 字段 | 类型 | 约束 |
|---|---|---|
| id | UUID | PK |
| session_id | UUID | FK → review_sessions, CASCADE, NOT NULL |
| knowledge_point_id | UUID | FK, CASCADE, NOT NULL |
| question / user_answer | TEXT | NOT NULL |
| score | SMALLINT | NOT NULL，0-100 |
| covered_points / missing_points / weak_points | JSONB | NULL |
| evaluation | TEXT | NULL |
| created_at | TIMESTAMPTZ | NOT NULL |

## knowledge_supplements

| 字段 | 类型 | 约束 |
|---|---|---|
| id | UUID | PK |
| knowledge_point_id | UUID | FK, SET NULL, NULL |
| query / content | TEXT | NOT NULL |
| source_url | TEXT | NULL |
| source_title | VARCHAR(500) | NULL |
| status | VARCHAR(20) | NOT NULL，pending / reviewed / integrated |
| created_at / updated_at | TIMESTAMPTZ | NOT NULL |

## 约定

- 所有时间列均为 `TIMESTAMP(timezone=True)`，默认值用 `lambda: datetime.now(timezone.utc)`，禁用 `datetime.utcnow`
- 单用户，不做多租户
- `MAX_RETRY = 3`（`app/crud/task.py`），解析与向量化共用
