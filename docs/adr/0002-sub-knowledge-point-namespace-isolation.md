# ADR-002: 子知识点命名空间隔离

**Status:** Accepted  
**Date:** 2026-09-29  
**Deciders:** 项目团队  

## Context

用户可能在不同的 Markdown 文件中使用相同的术语。例如：
- `rag/embedding.md` → 生成子知识点 "Embedding"
- `deep_learning/embedding.md` → 同样生成子知识点 "Embedding"

需要决定这两个 "Embedding" 是同一个知识点，还是两个独立的知识点。

## Decision

**不同大知识点下的同名子知识点是独立的。**

子知识点的唯一标识格式：`大知识点.子知识点名称`

例如：
- `RAG.Embedding`
- `DeepLearning.Embedding`

这两个是不同的知识点，有独立的掌握度、复习记录。

## Rationale

**为什么要隔离？**

1. **语义上确实不同** - 不同领域的同名概念往往有不同的侧重点
   - RAG 的 Embedding 侧重文本向量化、检索
   - DeepLearning 的 Embedding 侧重神经网络层、词向量

2. **避免知识混淆** - 如果合并，用户复习 RAG.Embedding 时可能看到深度学习相关的内容，造成困扰

3. **掌握度追踪更精确** - 用户可能对 RAG 的 Embedding 很熟悉，但对深度学习的 Embedding 不熟悉，分开追踪更准确

4. **实现简单** - 不需要 LLM 判断"这两个 Embedding 是否是同一概念"这种复杂逻辑

**为什么不用更复杂的方案？**

- **全局去重** - 会导致语义不同的概念被错误合并
- **LLM 智能判断** - 增加系统复杂度，且判断不一定准确
- **用户手动合并** - 增加用户负担

## Consequences

**Positive:**
- 数据库设计清晰：`sub_knowledge_points` 表的主键可以是 `(kp_id, name)` 或使用组合唯一索引
- 不需要额外的去重或合并逻辑
- 用户可以通过 Markdown 文件组织方式控制知识点粒度

**Negative:**
- 如果用户确实想要合并两个概念（例如认为它们是同一个），系统不支持
- UI 展示时需要显示完整路径（如 `RAG.Embedding`）以避免混淆

**Mitigations:**
- 在知识库 UI 中清晰展示层级关系
- 未来版本可以考虑支持"知识点关联"功能（不合并，但标记为相关）
