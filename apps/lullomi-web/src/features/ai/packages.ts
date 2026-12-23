import type { S } from '../../shared/http'
import { labels } from './workflow'
export type Bundle = S['DefinitionPackage']
export type Kind = 'skills' | 'workflows'
export type Recipe = S['SkillDetail'] | S['WorkflowDetail']
export type BindingKey = 'agent_version_id' | 'model_profile_id' | 'version_id' | 'equals'
export type ExchangeNode = {
  id: string
  type: string
  bindings?: BindingKey[]
  inputs?: Record<string, string>
  source?: string
  when?: string
  optional?: boolean
  operation?: string
  rounds?: number
}
export const bindings: Record<BindingKey, string> = {
  agent_version_id: '智能体',
  model_profile_id: '模型',
  version_id: '子流程',
  equals: '条件值',
}
export const verdict: Record<string, string> = {
  pending: '待审核',
  approved: '已发布',
  rejected: '已退回',
}
export const filesOf = (d: Bundle['definition']) => (d.files ?? {}) as Record<string, string>
export function newest(rows: Recipe[]) {
  const latest = new Map<string, Recipe>()
  for (const row of rows) {
    const last = latest.get(row.definition_id)
    if (!last || last.version < row.version) latest.set(row.definition_id, row)
  }
  return [...latest.values()].reverse()
}
export const nodesOf = (d: Bundle['definition']) => (d.nodes ?? []) as ExchangeNode[]
export function readWorkflow(text: string): Bundle {
  let data: Bundle
  try {
    data = JSON.parse(text)
  } catch {
    throw Error('请使用导出的工作流 JSON 文件。')
  }
  const d = data?.definition
  const invalid = () => {
    throw Error('请导入仅含流程结构、无私人配置的工作流包。')
  }
  if (
    !d ||
    typeof data.title !== 'string' ||
    !data.title.trim() ||
    data.title.length > 160 ||
    Object.keys(data).some((k) => !['title', 'definition'].includes(k)) ||
    Object.keys(d).some((k) => !['nodes', 'edges'].includes(k)) ||
    !Array.isArray(d.nodes) ||
    !d.nodes.length ||
    d.nodes.length > 64 ||
    !Array.isArray(d.edges)
  )
    invalid()
  const allowed = [
    'id',
    'type',
    'operation',
    'rounds',
    'revision_checks',
    'inputs',
    'when',
    'source',
    'equals',
    'optional',
    'bindings',
  ]
  for (const n of nodesOf(d)) {
    if (
      !n ||
      Object.keys(n).some((k) => !allowed.includes(k)) ||
      typeof n.id !== 'string' ||
      !n.id ||
      !Object.hasOwn(labels, n.type)
    )
      invalid()
    if (
      n.bindings !== undefined &&
      (!Array.isArray(n.bindings) || !n.bindings.every((k) => Object.hasOwn(bindings, k)))
    )
      invalid()
  }
  return data
}
export function downloadArchive(name: string, encoded: string) {
  const raw = Uint8Array.from(atob(encoded), (ch) => ch.charCodeAt(0)),
    link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([raw], { type: 'application/zip' }))
  link.download = name + '.zip'
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 3000)
}
