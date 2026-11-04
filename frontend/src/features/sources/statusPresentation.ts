import type { KnownParseStatus } from '../../types/api'

type Tone = 'success' | 'progress' | 'warning' | 'danger' | 'neutral'
interface StatusPresentation { label: string; title: string; description: string; tone: Tone }
const presentation: Record<KnownParseStatus, StatusPresentation> = {
  pending: { label: '等待解析', tone: 'warning', title: '文档已上传，等待开始解析', description: '系统会在任务开始后更新状态。' },
  parsing: { label: '正在解析', tone: 'progress', title: '正在整理你的文档', description: '系统正在分析内容并生成知识点结构，请稍候。' },
  awaiting_confirm: { label: '等待确认', tone: 'warning', title: '解析完成，等待你的确认', description: '草稿已经生成，请检查知识点结构后再导入知识库。' },
  confirmed: { label: '已确认', tone: 'success', title: '知识点已确认导入', description: '你可以回到知识库浏览已导入的知识结构。' },
  rejected: { label: '已拒绝', tone: 'neutral', title: '这份解析草稿已被拒绝', description: '草稿没有进入知识库，原始来源保留。' },
  failed: { label: '解析失败', tone: 'danger', title: '这份文档暂时无法解析', description: '请检查文档内容；当前没有手动重解析接口。相同内容再次上传可能提示重复。' },
}
export function sourceStatusPresentation(status: string): StatusPresentation {
  if (Object.prototype.hasOwnProperty.call(presentation, status)) return presentation[status as KnownParseStatus]
  return { label: '未知状态', tone: 'neutral', title: '暂时无法识别解析状态', description: '已停止自动查询。可以手动刷新状态，或稍后再查看。' }
}
