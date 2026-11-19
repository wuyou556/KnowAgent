# 文档解析与确认 HTTP 契约

接口前缀 `/api/v1`。上传与状态轮询接口不变；解析完成仍为 `awaiting_confirm`，须由用户确认后才入库。分类列表可从 `GET /knowledge-points` 的 `categories` 中读取 `id` 和 `title`。

## 查询草稿

`GET /sources/{source_id}/result` 保留 `source_id`、`parse_status`、`retry_count`、`parse_error` 和 `parsed_result`。`parsed_result` 为 null 或以下结构：

```json
{"categories":[{"category_id":"00000000-0000-0000-0000-000000000001","title":"Python","knowledge_points":[{"title":"异步","content":"## 异步\n正文"}]},{"category_id":null,"title":"网络","knowledge_points":[{"title":"HTTP","content":"## HTTP\n正文"}]}],"parse_method":"heading_classification","fallback_reason":null}
```

`category_id` 是已有分类 ID；null 表示新建。`parse_method` 为 `heading_classification` 或 `full_text_fallback`；后者的 `fallback_reason` 说明兜底原因，正文是 LLM 生成，可能与原文不同。

## 确认草稿

`POST /sources/{source_id}/confirm` 的请求只接受 `categories`：

```json
{"categories":[{"category_id":"00000000-0000-0000-0000-000000000001","title":"Python","knowledge_points":[{"title":"异步","content":"## 异步\n正文"}]},{"category_id":null,"title":"网络","knowledge_points":[{"title":"HTTP","content":"## HTTP\n正文"}]}]}
```

每个分类必须显式提交 `category_id`。可选择已有分类或修改新分类名称及知识点内容。已有分类使用数据库名称，不由请求重命名；新分类名称不得与已有分类（忽略大小写及首尾空格）重复。目标分类失效或分类名称冲突返回 HTTP 409，草稿保留；示例：`{"success":false,"error_code":"CONFLICT","message":"分类名称已存在，请选择已有分类"}`。缺失必填字段返回 HTTP 422。成功响应沿用 Source 状态响应。

旧版前端不会提交 `category_id`，不能使用新确认接口；需按本文档调整后再使用。来源相关接口保持原样。
