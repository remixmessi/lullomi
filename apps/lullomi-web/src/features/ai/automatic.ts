import type { S } from '../../shared/http'
export type Automatic = S['AutomaticPolicy']
export type Feature = keyof Automatic['effective']
export type Trigger = S['AssistanceEvent']['event']
export const features = {
  inline: '行内补全',
  plot: '实时剧情一致性',
  character: '人物行为偏差提醒',
  foreshadow: '伏笔遗漏提醒',
  review: '定稿前自动审稿',
  extraction: '定稿后记忆提取',
  character_extraction: '人物状态提取',
} as const
export const keys = Object.keys(features) as Feature[]
export const presets = { conservative: '保守', balanced: '平衡', smart: '智能辅助' }
export function defaultValue(preset: Automatic['preset'], k: Feature) {
  if (preset === 'balanced' && k === 'review') return 'workflow'
  return (
    preset === 'smart' || (preset === 'balanced' && (k === 'extraction' || k === 'character_extraction'))
  )
}
export function canRequest(book: S['BookSettings'], event: Trigger) {
  const p = book.auto_trigger,
    e = p.effective
  if (!book.external_allowed || !p.model_profile_id) return false
  if (event === 'idle') return e.inline
  if (event === 'paragraph') return e.plot || e.character
  if (event === 'chapter') return e.foreshadow || e.plot
  return e.review === true
}
