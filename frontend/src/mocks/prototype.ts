import type { SourceTree } from '../types/knowledge'
import type { EditableDraft } from '../types/draft'

export type PrototypeSourceStatus = 'pending' | 'parsing' | 'awaiting_confirm' | 'confirmed' | 'rejected' | 'failed'

export interface PrototypeStatusItem {
  status: PrototypeSourceStatus
  label: string
  tone: 'success' | 'progress' | 'warning' | 'danger' | 'neutral'
  title: string
  description: string
  action: string
}

export const prototypeSources: SourceTree[] = [
  {
    source_id: 'source-python-001',
    source_name: 'Python 入门与实践.md',
    points: [
      { id: 'py-1', title: 'Python 基础语法', full_title: 'Python 基础语法', level: 1, children: [
        { id: 'py-1-1', title: '变量与数据类型', full_title: 'Python 基础语法 / 变量与数据类型', level: 2, children: [
          { id: 'py-1-1-1', title: '常见数据结构', full_title: 'Python 基础语法 / 变量与数据类型 / 常见数据结构', level: 3, children: [] },
          { id: 'py-1-1-2', title: '类型转换', full_title: 'Python 基础语法 / 变量与数据类型 / 类型转换', level: 3, children: [] },
        ] },
        { id: 'py-1-2', title: '控制流程', full_title: 'Python 基础语法 / 控制流程', level: 2, children: [
          { id: 'py-1-2-1', title: '条件判断与循环', full_title: 'Python 基础语法 / 控制流程 / 条件判断与循环', level: 3, children: [] },
        ] },
      ] },
      { id: 'py-2', title: '面向对象编程', full_title: '面向对象编程', level: 1, children: [
        { id: 'py-2-1', title: '类与对象', full_title: '面向对象编程 / 类与对象', level: 2, children: [
          { id: 'py-2-1-1', title: '封装、继承与多态', full_title: '面向对象编程 / 类与对象 / 封装、继承与多态', level: 3, children: [] },
        ] },
      ] },
    ],
  },
  {
    source_id: 'source-design-002',
    source_name: '产品设计方法论.markdown',
    points: [
      { id: 'design-1', title: '用户研究', full_title: '用户研究', level: 1, children: [
        { id: 'design-1-1', title: '访谈与观察', full_title: '用户研究 / 访谈与观察', level: 2, children: [
          { id: 'design-1-1-1', title: '半结构化访谈', full_title: '用户研究 / 访谈与观察 / 半结构化访谈', level: 3, children: [] },
        ] },
      ] },
      { id: 'design-2', title: '信息架构', full_title: '信息架构', level: 1, children: [
        { id: 'design-2-1', title: '内容组织', full_title: '信息架构 / 内容组织', level: 2, children: [
          { id: 'design-2-1-1', title: '分类与标签', full_title: '信息架构 / 内容组织 / 分类与标签', level: 3, children: [] },
        ] },
      ] },
    ],
  },
]

export const prototypeDraft: EditableDraft = {
  majorPoints: [
    { uiKey: 'major-1', title: 'Python 基础语法', children: [
      { uiKey: 'sub-1', title: '变量与数据类型', children: [
        { uiKey: 'leaf-1', title: '常见数据结构', content: 'Python 提供列表、元组、字典和集合等常见数据结构，用于组织和处理不同类型的数据。' },
        { uiKey: 'leaf-2', title: '类型转换', content: '可以使用 int、str、list 等内置函数，在不同数据类型之间进行转换。' },
      ] },
      { uiKey: 'sub-2', title: '控制流程', children: [
        { uiKey: 'leaf-3', title: '条件判断与循环', content: '通过 if、for 和 while 语句，可以表达分支逻辑与重复执行的任务。' },
      ] },
    ] },
    { uiKey: 'major-2', title: '面向对象编程', children: [
      { uiKey: 'sub-3', title: '类与对象', children: [
        { uiKey: 'leaf-4', title: '封装、继承与多态', content: '面向对象设计通过封装、继承和多态组织代码，使复杂系统更易于维护。' },
      ] },
    ] },
  ],
}

export const prototypeStatuses: PrototypeStatusItem[] = [
  { status: 'pending', label: '等待解析', tone: 'warning', title: '文档已上传，等待开始解析', description: '系统即将读取文档并生成知识点结构。', action: '查看知识库' },
  { status: 'parsing', label: '正在解析', tone: 'progress', title: '正在整理你的文档', description: '系统正在分析内容并生成知识点结构，请稍候。', action: '返回知识库' },
  { status: 'awaiting_confirm', label: '等待确认', tone: 'warning', title: '解析完成，等待你的确认', description: '草稿已经生成，请检查知识点结构后再导入知识库。', action: '查看解析草稿' },
  { status: 'confirmed', label: '已确认', tone: 'success', title: '知识点已成功加入知识库', description: '这份文档已经完成整理，你可以回到知识库继续浏览。', action: '查看知识库' },
  { status: 'rejected', label: '已拒绝', tone: 'neutral', title: '这份解析草稿已被拒绝', description: '草稿没有进入知识库，你可以重新上传另一份文档。', action: '上传新文档' },
  { status: 'failed', label: '解析失败', tone: 'danger', title: '这份文档暂时无法解析', description: '解析过程中遇到问题，请检查文档内容后重试。', action: '重新上传' },
]

export function clonePrototypeDraft(): EditableDraft {
  return JSON.parse(JSON.stringify(prototypeDraft)) as EditableDraft
}
