import type { S } from '../../shared/http'
export const steps = [
  { name: '灵感', fields: ['一句话灵感'] },
  { name: '题材定位', fields: ['目标读者', '核心卖点与方向'] },
  { name: '世界与人物', fields: ['故事发生在哪里', '主角与目标', '人物关系', '不可改动的设定'] },
  { name: '剧情线', fields: ['主线与支线', '冲突与伏笔'] },
  { name: '章节大纲', fields: ['全书大纲', '分卷大纲', '章节细纲'] },
]
export type Guide = Required<S['Guide']>
export type Plan = S['PlanningInfo']
export function checkpoint(guide: Guide): Guide {
  const fields: Record<string, string> = {}
  for (const label of steps.flatMap((s) => s.fields)) {
    const text = guide.fields[label]?.trim()
    if (text) fields[label] = text
  }
  return { step: guide.step, fields, locked: guide.locked.filter((label) => !!fields[label]) }
}
export function restore(items: Plan[]): Guide {
  for (const item of items) {
    if (item.mode !== 'wizard' || !['pending', 'accepted'].includes(item.status)) continue
    const data = item.proposal.guide as Partial<Guide> | undefined
    if (
      !data ||
      typeof data.step !== 'number' ||
      !steps[data.step] ||
      !data.fields ||
      !Array.isArray(data.locked) ||
      !Object.entries(data.fields).every(
        ([label, value]) =>
          steps.some((step) => step.fields.includes(label)) && typeof value === 'string',
      )
    )
      continue
    const draft = checkpoint({ step: data.step, fields: data.fields, locked: data.locked })
    return draft
  }
  return { step: 0, fields: {}, locked: [] }
}
