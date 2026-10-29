# KnowAgent 前端协作约定

> 本文件是 `frontend/` 目录及其后代目录的当前工作约束。前端开发由当前 Codex 负责；后端由 Claude 负责。双方必须通过既有 API 契约协作，不直接修改对方负责的代码区域。
>
> 本文件是时效性文档。每完成一个前端阶段、发生 API 契约变化、发现实际代码与规划不一致，必须先更新本文件，再继续后续工作。

## 1. 当前状态

- **文档更新时间**：2026-10-29（视觉设计与静态原型进行中）
- **当前负责人**：Codex（前端）
- **后端负责人**：Claude（后端）
- **当前阶段**：视觉设计与静态原型——在已完成阶段 1、2 的基础上，先交付五页 Mock 原型供 UI 评审；尚未接入真实业务
- **下一阶段**：等待用户浏览器评审并确认 UI 后，再逐阶段接入真实 API；不得自动推进
- **当前允许的范围**：仅创建和修改 `frontend/` 内的设计 Token、布局、组件、五页静态原型、Mock 数据、前端检查与文档
- **当前明确禁止**：修改 `backend/`、根目录后端配置、数据库迁移、后端依赖、后端 API 实现或后端业务逻辑；本阶段不接入真实 API、不实现真实上传/保存/轮询，不修改 API 契约

## 2. 目录边界与协作隔离

### 前端负责区域

前端所有代码、依赖、构建配置、测试和文档必须放在：

```text
D:\StudyProject\KnowAgent\frontend\
```

前端不得把代码写入 `backend/`，不得通过修改后端代码来适配前端。前端如发现接口无法满足需求，应记录问题并与后端负责人确认，不得自行改变 API 契约。

### 后端负责区域

以下区域由 Claude 负责，前端不得修改：

```text
D:\StudyProject\KnowAgent\backend\
D:\StudyProject\KnowAgent\docker-compose.yml
D:\StudyProject\KnowAgent\alembic.ini
D:\StudyProject\KnowAgent\CLAUDE.md
D:\StudyProject\KnowAgent\CONTEXT.md
```

根目录中的后端文档和配置也视为后端区域；除非用户明确授权，不要为了前端开发修改它们。

### 跨边界协作规则

1. 前端只消费真实存在的 HTTP API，不根据数据库模型、规划文档或未来功能虚构接口。
2. 后端 API 发生变化时，先核实实际代码和可用环境，再更新前端类型、接口封装和本文件中的契约记录。
3. 不在前端提交中顺手修复后端问题；应单独记录后端问题及其影响。
4. 不创建后端代理路由、BFF 或临时接口来绕过现有契约。
5. 若必须跨边界变更，先停止相关实现并取得用户明确授权。

## 3. 当前真实后端接口契约

后端 API 根路径为 `/api/v1`。成功响应不使用统一的 `{ data: ... }` 包装；前端必须按各接口的真实响应解析。

### 3.1 上传 Markdown

```text
POST /api/v1/upload/markdown
Content-Type: multipart/form-data
字段：file（必填，单个文件）
```

成功响应：

```ts
{
  success: boolean;
  message: string;
  source_id: string;
  filename: string;
  size: number;
  content_hash: string;
  parse_status: string;
  created_at: string;
}
```

后端实际约束：支持 `.md` 和 `.markdown`；最大 10 MiB；内容必须能按 UTF-8 读取；相同内容可能返回 409 重复。上传进度只表示文件传输进度，不表示解析进度。

### 3.2 查询 source 状态

```text
GET /api/v1/sources/{source_id}
```

响应：

```ts
{
  source_id: string;
  parse_status: string;
  retry_count: number;
  parse_error: string | null;
}
```

已知状态：

```text
pending | parsing | awaiting_confirm | confirmed | rejected | failed
```

前端必须保留未知状态的防御性展示，不得把未知状态默认为已完成或失败。

### 3.3 查询解析结果

```text
GET /api/v1/sources/{source_id}/result
```

响应：

```ts
{
  source_id: string;
  parse_status: string;
  retry_count: number;
  parse_error: string | null;
  parsed_result: Record<string, unknown> | null;
}
```

正常草稿通常是三层结构，第一、二层有 `full_title` 和 `level`，第三层另有 `content`：

```ts
{
  major_points: Array<{
    title: string;
    full_title: string;
    level: number;
    children: Array<{
      title: string;
      full_title: string;
      level: number;
      children: Array<{
        title: string;
        full_title: string;
        level: number;
        content: string;
      }>;
    }>;
  }>;
}
```

由于后端 schema 对 `parsed_result` 只声明为 `dict | null`，前端必须先做结构检查，再进入编辑器。

2026-10-27 阶段 2 复核：`knowledge_parse.py` 中第一、二层的 `children` 使用 `default_factory=list`，省略时可按后端规则适配为空数组，显式 `null` 或非数组非法；顶层 `major_points`、各层 `title`、第三层 `content` 必需。空数组和空字符串没有 Schema 最小长度限制，前端不得自行改为不合法。`full_title`、`level` 是派生信息，确认 DTO 不包含它们。草稿适配器在这些字段出现时检查类型与层级，拒绝第三层下的非空子节点。

### 3.4 确认解析草稿

```text
POST /api/v1/sources/{source_id}/confirm
Content-Type: application/json
```

请求体只能使用以下业务字段：

```ts
{
  major_points: Array<{
    title: string;
    children: Array<{
      title: string;
      children: Array<{
        title: string;
        content: string;
      }>;
    }>;
  }>;
}
```

不要提交 `full_title`、`level`、数据库 ID、UI key 或其他编辑器字段。后端会重新计算完整路径并写入知识点树。

仅 `awaiting_confirm` 状态允许确认。成功后 source 状态为 `confirmed`，服务器端草稿会清除。

### 3.5 拒绝解析草稿

```text
POST /api/v1/sources/{source_id}/reject
```

无请求体。仅 `awaiting_confirm` 状态允许拒绝。成功后 source 状态为 `rejected`，服务器端草稿会清除，原文件和 source 保留。

### 3.6 获取知识点树

```text
GET /api/v1/knowledge-points
```

注意：路径没有结尾 `/`。

响应：

```ts
{
  sources: Array<{
    source_id: string;
    source_name: string;
    points: Array<{
      id: string;
      title: string;
      full_title: string;
      level: number;
      children: KnowledgePointNode[];
    }>;
  }>;
}
```

该接口不返回正文、向量化状态、掌握度、分页、搜索结果或知识点详情。

### 3.7 辅助接口

```text
GET /health  -> { status: "ok" }
GET /         -> { message: "LearnAgent API is running" }
```

`/health` 只表示健康端点可访问，不能据此判断数据库或 worker 正常。

## 4. 错误处理约定

前端请求层必须兼容以下真实错误形态，不得假设所有错误都是同一种 JSON：

1. 业务异常：

   ```json
   { "success": false, "error_code": "...", "message": "..." }
   ```

2. 重复上传错误可能额外包含 `existing_filename`，但没有已有 `source_id`。
3. FastAPI HTTP 错误：

   ```json
   { "detail": "..." }
   ```

4. 请求校验错误：`detail` 可能是包含 `loc`、`msg`、`type` 的数组。
5. 网络失败、超时、取消请求可能没有 HTTP 响应。
6. 后端 DEBUG 模式下，异常响应可能是文本或 HTML；前端不得把响应内容当 HTML 直接渲染。

错误处理原则：

- 400/422：优先定位输入或请求结构问题。
- 404：资源不存在；状态轮询应停止。
- 409：显示重复文件信息，不擅自推断 source ID。
- 500/502：保留用户编辑内容，显示可重试的人工操作；不要自动重试写请求。
- 写请求超时后，先查询状态再决定下一步；不能直接认为请求未执行。
- 取消请求不应被当作普通失败提示。

## 5. 页面与路由范围

首版只实现后端实际支持的页面：

```text
/                         -> 重定向到 /knowledge
/knowledge                -> 已确认知识点树
/upload                   -> Markdown 上传
/sources/:sourceId       -> 解析状态与轮询
/sources/:sourceId/confirm -> 解析草稿编辑、确认、拒绝
/:pathMatch(.*)*         -> 404
```

首版不得创建以下没有真实 API 支撑的页面或操作：

- 服务端来源列表或完整上传历史
- 文件下载
- 已确认知识点正文详情或正文修改
- Agent 对话
- SSE/WebSocket 实时会话
- 掌握度、复习、统计图表
- 删除、重解析、取消任务
- 向量化进度或向量就绪标记

“最近上传”若实现，只能表示当前浏览器本地记录的 source 元数据，必须明确标注，不得显示为服务端历史。

## 6. 技术和结构约定

计划技术栈：

- Vue 3 + Composition API
- TypeScript
- Vite
- Vue Router
- Element Plus
- Axios
- CSS 变量和局部样式
- 阶段 2 已加入 Vitest；Vue Test Utils 留待确有页面组件测试需求时再评估

前端工程已在阶段 1 初始化，沿用 Vue 3、TypeScript、Vite、Vue Router、Element Plus 和 Axios。阶段 2 仅新增 Vitest 开发依赖；不引入重复 HTTP 客户端、Schema 框架或组件测试运行环境。

建议目录结构：

```text
frontend/
├─ src/
│  ├─ app/                 # 应用入口、路由、壳层
│  ├─ views/               # 页面级组件
│  ├─ features/            # 上传、source、知识树业务组件与 composable
│  ├─ components/common/   # 可复用加载、空态、错误组件
│  ├─ api/                 # 真实 API 请求封装
│  ├─ types/               # API 响应、编辑模型、提交 DTO
│  ├─ state/               # 仅保留必要的浏览器共享状态
│  ├─ utils/               # 错误、存储、格式化等工具
│  └─ styles/              # 设计 token、基础样式、布局
├─ tests/                  # 前端测试
└─ README.md
```

职责约束：

- `views` 负责页面组合和路由参数，不直接拼接请求。
- `api` 保留后端原始响应形状，不擅自增加统一响应包装。
- API 类型、可编辑草稿类型、确认 DTO 必须分开。
- UI key 只能存在于前端编辑模型，不能发送给后端。
- 不把所有接口响应放入全局状态；页面状态优先使用 composable。
- 不使用 `v-html` 渲染后端文本。
- 不把后端数据库模型当作前端接口契约。

## 7. 异步、轮询和本地状态

> 以下规则适用于后续真实 API 接入阶段；当前静态原型不启动真实请求或状态轮询。

### 状态轮询

- 进入 source 页面后立即请求一次。
- `pending`、`parsing` 时采用“请求完成后再安排下一次”的 `setTimeout`，建议初始约 3 秒。
- 网络错误采用有限退避，例如 5、10、20、30 秒，并提供手动恢复。
- `awaiting_confirm`、`confirmed`、`rejected`、`failed` 停止轮询。
- 离开页面、切换 source ID、页面隐藏或离线时应暂停/取消请求；恢复时重新查询。
- 同一 source 不能有重叠的状态请求。
- 不展示后端没有提供的百分比、队列位置、ETA 或 worker 在线状态。

### 草稿保护

- 接口刷新不能覆盖用户已经修改的 dirty 草稿。
- 确认或拒绝提交期间禁用重复操作。
- 提交失败、异常或结果未知时保留编辑内容。
- 默认不把完整正文放入长期 localStorage；如实现临时恢复，只能使用明确版本、source ID 匹配的 sessionStorage，并提供恢复/丢弃操作。

### 本地最近记录

可选地保存有限数量的 source ID、文件名、创建时间和最近状态。不得保存密钥、数据库连接信息或不必要的完整文件内容。清除本地记录不会删除后端数据。

## 8. 前端阶段推进规则

每次只推进一个可验收阶段，不一次性开发整个前端。

2026-10-29 用户调整顺序：阶段 2 后先完成「视觉设计与五页静态原型」，等待 UI 评审；以下阶段 3–6 保留为真实业务接入路线，不代表当前已获授权。

### 阶段 1：工程骨架

目标：建立前端项目、基础路由、布局、样式、开发代理和检查脚本。

验收：所有文件位于 `frontend/`；页面可直接访问；类型检查和构建通过；不调用写接口。

### 阶段 2：API 层与数据适配

目标：实现六个真实业务 API 的类型、请求封装、错误分类、草稿结构检查和确认 DTO 转换。

验收：路径、方法、请求体和响应字段与本文件一致；不自动重试写请求；异常响应均有测试覆盖。

### 阶段 3：知识库页面

目标：完成 K1 只读知识树展示。

验收：正确处理加载、空树、筛选无结果和请求失败；不添加正文详情或删除等虚构操作。

### 阶段 4：上传与状态页面

目标：完成 U1 上传、上传进度、本地最近记录和 S1 轮询。

验收：传输完成与解析完成分开；轮询无重叠；离页停止；网络错误可恢复；上传超时不自动重传。

### 阶段 5：草稿确认页面

目标：完成 S2/S3/S4、编辑、确认、拒绝和结果未知处理。

验收：仅在 `awaiting_confirm` 开放操作；请求体只含后端字段；提交失败不丢草稿；成功后刷新 K1 展示真实结果。

### 阶段 6：整体验收与交付

目标：完成跨页面流程、无障碍、响应式、构建和部署文档。

验收：上传—解析—确认—知识树和拒绝流程均可完成；前端构建不含后端密钥；后端目录没有被前端任务修改。

## 9. 每次开发前后必须执行的文档维护

### 开始工作前

1. 阅读当前 `frontend/AGENTS.md`。
2. 检查本文件的“当前状态”和“下一阶段”。
3. 读取实际代码，确认 API、目录和配置仍与本文件一致。
4. 如发现不一致，先更新“当前真实后端接口契约”或“当前状态”，再实现代码。

### 完成一个步骤后

必须更新本文件以下内容：

- 文档更新时间
- 当前阶段和下一阶段
- 已完成内容
- 当前已知限制或待确认事项
- 实际新增目录、脚本和依赖
- 验收结果和未通过项
- 变更记录

### 变更记录格式

在文件末尾追加一条记录，不删除历史记录：

```text
### YYYY-MM-DD — 阶段/主题
- 变更：
- 影响范围：
- 验收：
- 未解决问题：
- 后端协作事项：无 / 需 Claude 确认……
```

如果后端负责人修改了 API，必须在前端变更记录中写明：实际路径、方法、字段变化、兼容性影响和核验依据。

## 10. 当前变更记录

### 2026-10-27 — 创建前端协作约定

- 变更：创建独立的 `frontend/AGENTS.md`，记录前端边界、当前真实 API、页面范围、阶段计划和持续更新规则。
- 影响范围：仅前端协作规范；没有创建前端工程代码，没有修改后端文件。
- 验收：已确认仓库原先没有 `AGENTS.md`，也没有 `frontend/` 目录；本次仅新增前端规范文件。
- 未解决问题：前端工程尚未初始化；需要在后续阶段确认 Node.js 和包管理器版本。
- 后端协作事项：无。

## 11. 阶段 1 实际完成记录

### 工程与依赖

- 已在 `frontend/` 初始化独立 npm 工程。
- 实际依赖：Vue `3.5.44`、Vue Router `4.6.4`、Element Plus `2.14.7`、Axios `1.21.0`。
- 实际开发依赖：Vite `7.3.7`、TypeScript `5.9.3`、Vue TSC `3.3.13`、`@vitejs/plugin-vue 6.0.10`、`@types/node 24.x`。
- 已生成 `package-lock.json`，依赖安装无漏洞报告。
- npm scripts：`dev`、`typecheck`、`build`、`preview`。

### 已完成文件范围

- Vite、TypeScript、环境变量示例、HTML 入口和前端 `.gitignore`。
- Vue 应用入口、全局布局、history 路由和 404 路由。
- `/api/v1` 默认 API 地址、开发环境 `/api` 和 `/health` 代理。
- Axios 统一客户端、真实后端路径常量、基础 API 响应类型和错误类型。
- Element Plus 基础样式、按需注册阶段 1 所需组件、CSS 设计 token、全局布局样式。
- 业务路由当前使用基础设施占位页面；没有实现任何上传、轮询、知识树或确认业务。

### 阶段 1 验收

- `npm run typecheck`：通过。
- `npm run build`：通过。
- 构建产物位于 `frontend/dist/`，本次构建未修改后端目录。
- 初次构建曾出现 Vite 临时目录权限错误，已在前端目录授权范围内重试通过；没有关闭检查或隐藏错误。
- Element Plus 初始全量注册导致较大入口包，已改为阶段 1 组件按需注册；当前构建入口包约 135 KB，CSS 约 364 KB（gzip 约 52 KB / 49 KB）。

### 当前限制

- 业务页面仍是占位页，符合阶段 1 约束。
- API 层目前提供统一客户端、路径和类型基础设施；真实业务 API 方法与草稿适配留到阶段 2。
- 本阶段没有执行真实后端联调，没有启动 FastAPI、worker 或数据库服务。

### 2026-10-27 — 阶段 1 / 前端基础设施

- 变更：初始化 Vue 3 + TypeScript + Vite + Vue Router + Element Plus + Axios 前端基础设施，建立全局布局、占位路由、环境变量、统一请求客户端、错误类型、基础 API 类型和样式规范。
- 影响范围：仅 `frontend/`；未修改 `backend/` 或根目录后端配置。
- 验收：类型检查和生产构建通过；业务页面未实现；构建产物正常生成。
- 未解决问题：阶段 2 需要补充真实 API 函数、响应结构运行时检查和草稿 DTO 适配。
- 后端协作事项：无。


## 12. 阶段 2 实际完成记录

### API 与类型实现

- 新增 `src/api/upload.ts`、`src/api/sources.ts`、`src/api/knowledge.ts`，只通过 `src/api/client.ts` 发起请求。
- 已实现并核验真实接口：
  - `POST /upload/markdown`：`FormData` 字段 `file`，上传进度回调，支持 `AbortSignal`。
  - `GET /sources/{source_id}`：状态查询，支持取消。
  - `GET /sources/{source_id}/result`：结果查询，支持取消；`parsed_result: null` 保留为合法未就绪状态。
  - `POST /sources/{source_id}/confirm`：只接受确认 DTO。
  - `POST /sources/{source_id}/reject`：POST 请求不携带业务请求体。
  - `GET /knowledge-points`：知识树查询，允许空 `sources` 数组。
- `readRequest` 与 `writeRequest` 明确区分读取和写入；当前没有自动重试逻辑。
- `src/api/responseGuards.ts` 对上传、source 状态/结果和知识树响应做运行时结构检查，非法响应归类为 `invalid_response`。
- `src/types/source.ts`、`src/types/knowledge.ts`、`src/types/draft.ts` 分离服务端响应、知识树、解析草稿、编辑模型和确认 DTO。

### 错误处理

- `src/utils/errors.ts` 兼容业务错误、FastAPI `detail` 字符串、422 `detail` 数组、404/409/413/500、网络、超时和取消。
- 业务错误、422 校验错误、普通 HTTP 错误、无效响应和传输错误使用不同 `ApiError.kind`。
- 非 JSON、HTML 和 traceback 不进入页面可用的消息或详情字段；只保留安全展示元数据，包括 HTTP 状态、业务错误码、校验位置和重复文件名。
- Axios response interceptor 会把 `{ success: false, ... }` 业务失败转换为 `ApiError`，不把业务失败当作成功数据返回。

### 草稿适配

- `src/features/sources/draftAdapter.ts` 检查三层结构；遵循后端 Schema：第一、二层 `children` 缺省时按空数组处理，顶层 `major_points`、各层 `title` 和第三层 `content` 必须存在。
- `full_title`、`level` 只作为可选派生字段校验，不进入编辑模型和确认 DTO；第三层不得继续包含非空 children。
- 编辑模型使用会话内唯一 `uiKey`，适配过程不修改服务端原始对象。
- `toConfirmRequest` 使用白名单生成 `major_points`，不会发送 UI 标识或服务端派生字段。

### 依赖、脚本与测试

- 新增开发依赖 `vitest@4.1.12`，理由是为纯 API 封装、错误分类和草稿适配提供最小测试运行器；未新增 MSW、Zod、Vue Test Utils 或第二 HTTP 客户端。
- 新增脚本：`npm test` → `vitest run`。
- 测试文件：`src/api/__tests__/api.test.ts`、`src/features/sources/__tests__/draftAdapter.test.ts`。
- `npm run typecheck`：通过。
- `npm test`：通过，2 个测试文件、11 个测试通过。
- `npm run build`：通过，Vite 生产构建成功。

### 已知限制

- 未连接真实后端服务，接口字段正确性依据已复核的后端路由和 Schema；未执行数据库、LLM 或 worker 联调。
- 未实现任何业务页面；上传、知识库、状态轮询和草稿确认仍由后续阶段负责。
- API 方法支持取消，但取消、超时后的页面恢复策略和轮询调度留待阶段 4/5。
- 当前只提供响应结构检查，不提供通用缓存、重试或请求队列。

### 2026-10-27 — 阶段 2 / API 层、错误处理与草稿数据适配

- 变更：新增六个真实 API 方法、读写请求封装、响应 guards、安全错误分类、分层类型和草稿适配器；确认 DTO 仅发送后端要求的业务字段。
- 影响范围：仅 `frontend/`；未修改 `backend/`、数据库迁移、根目录配置或 API 契约。
- 验收：`npm run typecheck`、`npm test`（11/11）和 `npm run build` 均通过；未实现业务页面。
- 未解决问题：没有真实服务联调；后续页面需要按状态机处理取消、超时、404/409 及写请求结果未知场景。
- 后端协作事项：无；已依据 `backend/app/api/v1/*.py`、`backend/app/schemas/*.py` 和 `backend/app/main.py` 复核契约。
## 13. 2026-10-29 视觉设计与静态原型记录

### 当前阶段与边界

- 当前阶段：全站视觉设计与五页静态原型。
- 下一阶段：等待用户通过浏览器评审 UI；确认后再进入真实 API 接入，按知识库、上传/状态、草稿确认分阶段推进。
- 本阶段只使用 `src/mocks/prototype.ts` 和组件内的本地状态；不调用 `src/api/`，不发起真实业务请求，不修改后端。
- 原型中的“上传成功”“提交成功”“状态切换”均为演示反馈，不代表后端数据已创建或保存。

### 视觉规范

- 品牌主色：`#0F8F83`；浅背景：`#E5F5F1`；页面背景：`#F6F8F7`。
- 卡片白底、12px 圆角、轻量边框和阴影；按钮 8px 圆角；侧边栏桌面端 236px。
- 页面采用左侧导航 + 右侧内容区；移动端使用顶部菜单和可折叠侧栏。
- 状态色分别对应成功、进行中、警告、失败、未知，并同时显示文字或图标。
- 插画使用 CSS 轻量图形组件，不引入插画库或远程字体。

### 已完成文件范围

- 应用壳层：`src/app/AppShell.vue`、`src/app/router.ts`。
- 通用视觉组件：`src/components/common/BrandLockup.vue`、`StatusPill.vue`、`SoftIllustration.vue`、`PrototypeToolbar.vue`。
- 导航组件：`src/components/navigation/AppSidebar.vue`。
- 业务原型组件：`src/features/knowledge/SourceTreeCard.vue`、`KnowledgeTreeNode.vue`、`src/features/upload/UploadDropzone.vue`、`src/features/sources/DraftEditor.vue`。
- Mock 数据：`src/mocks/prototype.ts`。
- 页面：`src/views/KnowledgeView.vue`、`UploadView.vue`、`SourceStatusView.vue`、`SourceConfirmView.vue`、`NotFoundView.vue`。
- 设计样式：`src/styles/tokens.css`、`base.css`、`layout.css`。

### 页面与 Mock 交互

- `/knowledge`：Mock Source 与三级知识树、展开收起、标题筛选、加载/空数据/错误状态切换。
- `/upload`：文件扩展名和 10 MiB 前端校验、拖拽选择、模拟进度、取消、成功/失败原型状态；成功入口使用 Mock Source ID `source-python-001`。
- `/sources/:sourceId`：可切换 `pending`、`parsing`、`awaiting_confirm`、`confirmed`、`rejected`、`failed`，不显示后端未提供的百分比或 ETA。
- `/sources/:sourceId/confirm`：三级标题和正文编辑、展开收起、基础校验、确认/拒绝弹窗、提交中/成功/失败状态；失败保留当前本地草稿。
- `/:pathMatch(.*)*`：404 友好引导。
- 开发环境顶部的“原型预览”控件只在 `import.meta.env.DEV` 显示，生产构建不显示。

### 依赖与检查

- 未新增依赖；沿用既有 Vue 3、TypeScript、Vite、Vue Router、Element Plus、Axios 和 Vitest。
- `npm run typecheck`：通过。
- `npm run build`：通过；首次沙箱构建遇到 Vite 临时目录权限问题，按环境要求在前端目录授权后重试通过，未关闭检查。
- 使用本地 Edge + Playwright 复查五个路由、页面标题、移动端菜单展开；未安装浏览器或新增项目依赖。
- 本地预览：`npm run dev -- --host 127.0.0.1`，访问 `http://127.0.0.1:5173/`。

### 已知限制

- 页面仍是静态原型，真实 API 尚未接入；不应把 Mock 结果视为后端状态。
- 当前不实现真实轮询、上传取消请求、确认/拒绝请求或服务端错误恢复。
- 原型预览控件仅用于开发评审，生产构建中隐藏。
- 当前保留既有 API 层和阶段 2 测试，不对后端进行联调。

### 变更记录

- 变更：完成统一视觉 Token、桌面/移动端布局、五个页面、Mock 数据和可操作静态交互；修复桌面侧栏内容偏移、递归筛选和草稿基础校验。
- 影响范围：仅 `frontend/`；没有修改 `backend/`、根目录后端配置或 API 契约；没有新增依赖。
- 验收：五个路由可访问；桌面侧栏、移动端折叠菜单、上传模拟、状态切换、草稿弹窗和 404 入口已检查；类型检查和生产构建通过。
- 未解决问题：等待用户浏览器评审视觉方案；确认后再开始真实 API 接入。
- 后端协作事项：无。

## 14. 2026-10-29 — 视觉设计与静态原型最终验收

### 阶段状态

- 当前阶段：已完成全站统一视觉设计与五个页面静态原型。
- 下一阶段：等待用户在浏览器中评审 UI；用户确认后再进入真实 API 接入阶段。
- 本阶段已停止，不自动进入真实业务开发。

### 实际实现文件补充

- 通用组件：`src/components/common/AppIcon.vue`、`StateCard.vue`，以及既有的 `BrandLockup.vue`、`StatusPill.vue`、`SoftIllustration.vue`、`PrototypeToolbar.vue`。
- 知识库辅助逻辑：`src/features/knowledge/treeFilter.ts`。
- 草稿辅助逻辑：`src/features/sources/draftValidation.ts`。
- Mock 会话和模拟流程：`src/mocks/session.ts`、`src/mocks/simulation.ts`。
- 页面与路由：`src/views/KnowledgeView.vue`、`UploadView.vue`、`SourceStatusView.vue`、`SourceConfirmView.vue`、`NotFoundView.vue`，以及 `src/app/router.ts`、`src/app/AppShell.vue`。
- 既有阶段 2 API 层仍保留，但本阶段页面没有导入或调用 `src/api/`。

### 视觉与交互边界

- 统一使用 `src/styles/tokens.css`、`base.css`、`layout.css` 中的颜色、间距、字体、圆角和响应式规则。
- 页面仅使用本地 Mock 数据和会话级内存状态；上传、解析状态、确认和拒绝均为模拟行为。
- 不显示后端未提供的解析百分比、预计剩余时间、分页、掌握度、删除、下载或 Agent 入口。
- 开发预览工具仅在 `import.meta.env.DEV` 下显示，生产构建不会出现。

### 最终检查结果

- `npm run typecheck`：通过。
- `npm run build`：通过，Vite 生产构建成功。
- `npm test`：通过，2 个测试文件、11 个测试通过。
- 测试覆盖仍包含阶段 2 的 API 封装、错误分类、草稿适配和确认 DTO 字段边界；本阶段未新增测试依赖。
- 浏览器复查：已检查知识库、上传、解析状态、草稿确认、404 路由，以及桌面侧栏、移动端菜单和主要 Mock 交互。

### 预览

- 启动命令：`npm run dev -- --host 127.0.0.1`
- 预览地址：`http://127.0.0.1:5173/`
- 页面入口：`/knowledge`、`/upload`、`/sources/source-python-001`、`/sources/source-python-001/confirm`；任意未知路径进入 404。

### 已知限制

- 尚未连接真实业务 API，也没有真实上传、轮询、确认、拒绝或服务端错误恢复。
- Mock Source ID、状态和提交结果仅用于视觉评审，不代表后端数据。
- 视觉验收以用户浏览器评审为准；确认前不进入真实 API 接入。

### 变更记录

- 变更：完成五页原型的最终检查，补充完整文件清单和验收结果。
- 影响范围：仅 `frontend/`；未修改后端、数据库、根目录后端配置或 API 契约；未新增依赖。
- 后端协作事项：无。
