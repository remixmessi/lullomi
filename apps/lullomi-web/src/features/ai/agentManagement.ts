import { ListTree, PenLine, ScanSearch, Feather, Bot } from '@lucide/vue'

const templates = {
  outline: { icon: ListTree, purpose: '章纲策划' },
  writer: { icon: PenLine, purpose: '正文创作' },
  continuity: { icon: ScanSearch, purpose: '剧情核对' },
  style: { icon: Feather, purpose: '文风审核' },
}
const template = (key: string) => templates[key as keyof typeof templates]
export const roleIcon = (key: string) => template(key)?.icon || Bot
export const rolePurpose = (key: string) => template(key)?.purpose || '自定义角色'

export const origins: Record<string, string> = {
  task: '任务模型',
  agent: '角色模型',
  node: '节点指定',
  override: '本次覆盖',
  candidate: '逐稿指定',
}
export function differences(before: Record<string, string>, after: Record<string, string>) {
  return Object.keys(after)
    .filter((k) => before[k] !== after[k])
    .map((k) => [k, before[k], after[k]])
}
