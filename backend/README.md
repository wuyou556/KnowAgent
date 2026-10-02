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
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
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
- `user_knowledge_states`: 用户掌握状态

### 复习相关表
- `review_sessions`: 复习会话
- `review_records`: 复习问答记录

### RAG 相关表
- `knowledge_chunks`: 文档分块与向量
- `knowledge_supplements`: MCP 外部知识补充
