import type { S } from '../../shared/http'
export type Source = NonNullable<S['AgentDefinition']['context_sources']>[number]
export type Tool = NonNullable<S['AgentDefinition']['tools']>[number]
export const sources: Record<Source, string> = {
  facts: '确认事实',
  states: '人物状态',
  worlds: '世界设定',
  notes: '手记素材',
  references: '前文',
  style: '文风',
}
export const tools: Record<Tool, Source> = {
  search_notes: 'notes',
  search_facts: 'facts',
  search_references: 'references',
}
export const allSources = Object.keys(sources) as Source[]
export const allTools = Object.keys(tools) as Tool[]
export const toolLabel = (name: string) =>
  Object.hasOwn(tools, name) ? '检索' + sources[tools[name as Tool]] : name
export type Options = Pick<
  S['TaskIn'],
  | 'max_tool_rounds'
  | 'allowed_tools'
  | 'overrides'
  | 'candidate_profile_ids'
  | 'fallback_profile_id'
  | 'max_revision_rounds'
>
