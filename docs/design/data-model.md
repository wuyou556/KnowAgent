表名	用途
knowledge_sources	Markdown / MCP / 手动补充等知识来源
knowledge_points	三层知识点树 + 详细讲解内容
knowledge_point_prerequisites	知识点前置依赖
user_knowledge_states	用户知识掌握状态
review_sessions	复习会话
review_records	每轮复习问答与评估记录
knowledge_chunks	RAG 文档分块与向量
knowledge_supplements	MCP 外部知识补充记录
knowledge_sources
字段	类型	约束
id	UUID	PK
name	VARCHAR(255)	NOT NULL
source_type	VARCHAR(30)	NOT NULL
content_hash	VARCHAR(64)	UNIQUE, NOT NULL
original_content	TEXT	NOT NULL
created_at	TIMESTAMPTZ	NOT NULL
updated_at	TIMESTAMPTZ	NOT NULL
knowledge_points
字段	类型	约束
id	UUID	PK
source_id	UUID	FK, NOT NULL
parent_id	UUID	FK, NULL
title	VARCHAR(200)	NOT NULL
full_title	VARCHAR(500)	UNIQUE, NOT NULL
level	SMALLINT	NOT NULL
content	TEXT	NULL
created_at	TIMESTAMPTZ	NOT NULL
updated_at	TIMESTAMPTZ	NOT NULL
knowledge_point_prerequisites
字段	类型	约束
knowledge_point_id	UUID	PK, FK
prerequisite_id	UUID	PK, FK
created_at	TIMESTAMPTZ	NOT NULL
user_knowledge_states
字段	类型	约束
knowledge_point_id	UUID	PK, FK
mastery_level	SMALLINT	NOT NULL
last_reviewed_at	TIMESTAMPTZ	NULL
next_review_at	TIMESTAMPTZ	NULL
review_count	INTEGER	DEFAULT 0
correct_count	INTEGER	DEFAULT 0
wrong_count	INTEGER	DEFAULT 0
weak_points	JSONB	NULL
updated_at	TIMESTAMPTZ	NOT NULL
review_sessions
字段	类型	约束
id	UUID	PK
knowledge_point_id	UUID	FK, NOT NULL
current_knowledge_point_id	UUID	FK, NULL
status	VARCHAR(20)	NOT NULL
started_at	TIMESTAMPTZ	NOT NULL
ended_at	TIMESTAMPTZ	NULL
created_at	TIMESTAMPTZ	NOT NULL
updated_at	TIMESTAMPTZ	NOT NULL
review_records
字段	类型	约束
id	UUID	PK
session_id	UUID	FK, NOT NULL
knowledge_point_id	UUID	FK, NOT NULL
question	TEXT	NOT NULL
user_answer	TEXT	NOT NULL
score	SMALLINT	NOT NULL
covered_points	JSONB	NULL
missing_points	JSONB	NULL
weak_points	JSONB	NULL
evaluation	TEXT	NULL
created_at	TIMESTAMPTZ	NOT NULL
knowledge_chunks
字段	类型	约束
id	UUID	PK
knowledge_point_id	UUID	FK, NOT NULL
content	TEXT	NOT NULL
chunk_index	INTEGER	NOT NULL
token_count	INTEGER	NULL
embedding	VECTOR(1024)	NULL
created_at	TIMESTAMPTZ	NOT NULL
updated_at	TIMESTAMPTZ	NOT NULL
knowledge_supplements
字段	类型	约束
id	UUID	PK
knowledge_point_id	UUID	FK, NULL
query	TEXT	NOT NULL
content	TEXT	NOT NULL
source_url	TEXT	NULL
source_title	VARCHAR(500)	NULL
status	VARCHAR(20)	NOT NULL
created_at	TIMESTAMPTZ	NOT NULL
updated_at	TIMESTAMPTZ	NOT NULL