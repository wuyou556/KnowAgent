# 系统 Skill

每个 Skill 使用独立目录与 `SKILL.md`。文件开头使用 YAML 元数据，例如：

```markdown
---
name: study-guide
description: 指导用户制定学习计划。
---

此处填写 Skill 正文。
```

目录名和 `name` 必须一致，使用小写字母、数字及连字符。Agent 启动时发现元数据，通过 `load_skill` 按需读取文件，工具结果保存在对话历史中。重启服务以发现新增或变更的元数据；每次调用读取当前文件，历史工具结果保持不变。
