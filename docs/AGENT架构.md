# 笔记解析链路
上传 -> 保存原始文件 -> 创建 knowledge_sources -> Worker → 文档解析 ParseService.parse() → 草稿保存 → 前端查询/确认

ParseService.parse()
    ├─ 读取原始 Markdown
    ├─ 查询已有 Category
    ├─ 按 H1/H2 结构切分
    ├─ 正常路径：调用一次分类 LLM
    └─ 兜底路径：调用全文解析 LLM

用户编辑、确认或拒绝
    ├─ confirm
    │   ├─ 创建或复用 Category
    │   ├─ 创建 KnowledgePoint
    │   ├─ 保存 Markdown 文件
    │   ├─ 解析 content_titles
    │   ├─ 创建 Chunk
    │   └─ parse_status = confirmed
    └─ reject
        └─ parse_status = rejected



# tool模块：

## graph: 
validate_tool_calls -> run_tools -> agent

## 异常处理：
- 工具存在检查，权限检查，工具执行次数限制 在 graph 中 validate_tool_calls 节点，校验不通过存 rejected_tool_messages字段，跳过执行
- 参数校验，异常处理在executor中实现

## rag模块
- 以tool形式供agent调用
- query扩写由agent判断是否需要以及扩写为什么
- 每个用户query应当进行拆分，避免一个query包含多个知识点



# 数据库表

- category 知识点分类
- knowledge_points 知识点
- knowledge_chunks 将过长知识点切分，组成chunks，同时承担向量表任务
- knowledge_sources 指向笔记本地存储位置

