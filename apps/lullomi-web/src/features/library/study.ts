import type { S } from '../../shared/http'

type State = S['StudyProgress']
export const labels: Record<string, string> = {
  observation: '原文观察',
  inference: '推断',
  unsupported: '依据不足',
}

export function chapterProgress(chapters: State['chapters'], items: State['items']) {
  const groups = new Map<string, State['items']>()
  for (const part of items) {
    const parts = groups.get(part.chapter_key) ?? []
    parts.push(part)
    groups.set(part.chapter_key, parts)
  }
  return chapters.map((ch) => {
    const group = groups.get(ch.chapter_key) ?? []
    const done = group.filter((part) => part.status === 'completed').length
    const pending = ['uncertain', 'failed', 'running', 'queued'].find((status) =>
      group.some((part) => part.status === status),
    )
    return {
      ...ch,
      total: group.length,
      done,
      status: done && done === group.length ? 'completed' : (pending ?? 'unknown'),
    }
  })
}

export function quoteParts(
  row: Pick<S['StudyQuote'], 'text' | 'range_start' | 'range_end' | 'quote'>,
) {
  const { range_start: start, range_end: end, quote } = row
  const points = Array.from(row.text)
  if (
    start < 0 ||
    end <= start ||
    end > points.length ||
    points.slice(start, end).join('') !== quote
  )
    return
  return [points.slice(0, start).join(''), quote, points.slice(end).join('')]
}
export const noteTags = (raw: string) => [
  ...new Set(
    raw
      .split(/[、,，]/)
      .map((item) => item.trim())
      .filter(Boolean),
  ),
]

export const hints: Record<string, string> = {
  世界观: '规则、地理与代价',
  文风: '句读、用词与视角',
  写作手法: '铺垫、反转与留白',
  情节结构: '主线、节奏与转折',
  人物关系: '动机、冲突与变化',
  伏笔与回收: '埋设、误导与兑现',
}
export function orderedDimensions(values: Record<string, unknown>) {
  return [
    ...Object.keys(hints).filter((name) => Object.hasOwn(values, name)),
    ...Object.keys(values).filter((name) => !Object.hasOwn(hints, name)),
  ]
}

export function storySequence(
  chapters: State['chapters'],
  findings: Pick<S['StudyObservation'], 'evidence_chapters' | 'claim'>[],
) {
  type Step = { label: string; position?: number }
  const byChapter = new Map<string, number[]>()
  findings.forEach((row, position) => {
    const key = row.evidence_chapters[0]
    if (!key) return
    const indices = byChapter.get(key) ?? []
    indices.push(position)
    byChapter.set(key, indices)
  })
  const steps: Step[] = []
  let previous = 0
  for (const { chapter_key, ordinal } of chapters) {
    if (previous && ordinal > previous + 1) {
      const range =
        ordinal === previous + 2 ? String(previous + 1) : previous + 1 + '～' + (ordinal - 1)
      steps.push({ label: '第 ' + range + ' 章未选' })
    }
    previous = ordinal
    const positions = byChapter.get(chapter_key)
    const label = '第 ' + ordinal + ' 章'
    if (!positions) steps.push({ label: label + '暂无可定位的结论' })
    else
      for (const position of positions) {
        steps.push({ position, label: label + ' · ' + findings[position].claim })
      }
  }
  return steps
}
