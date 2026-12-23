import { list, type S } from '../../shared/http'
import { labels, type Step } from './workflow'

export type RetrySnapshot = {
  task: S['TaskDetail']
  rows: S['TraceEntry'][]
  flow?: S['WorkflowDetail']
}
export async function reviewRetry(
  path: string,
  task: S['TaskDetail'],
  flow?: S['WorkflowDetail'],
  trace?: S['TraceEntry'][],
): Promise<RetrySnapshot> {
  const rows = trace ?? (await list<S['TraceEntry']>(path + '/tasks/' + task.id + '/trace'))
  if (!flow && task.flow_version_id)
    flow = (await list<S['WorkflowDetail']>('/workflows')).find(
      (f) => f.id === task.flow_version_id,
    )
  return { task, rows, flow }
}
export function checkRetry(snapshot: RetrySnapshot, current?: S['TaskDetail']) {
  if (
    snapshot.task.id !== current?.id ||
    snapshot.task.generation !== current.generation ||
    current.status !== 'failed' ||
    !current.allowed_actions.includes('retry_node')
  )
    throw Error('任务已变化，请刷新后重新核对。')
}
function reviewer(node: Step) {
  if (node.type !== 'review') return
  if (node.id === 'continuity' && node.prompt?.startsWith('明鉴。')) return '明鉴'
  if (node.id === 'style' && node.prompt?.startsWith('清辞。')) return '清辞'
}
export function retrySummary(
  task: Pick<S['TaskDetail'], 'generation' | 'outputs'>,
  rows: Pick<S['TraceEntry'], 'generation' | 'node_path' | 'status'>[],
  nodes: Step[],
) {
  const states = new Map(
    rows
      .filter((r) => r.generation === task.generation && r.node_path.startsWith('flow/'))
      .map((r) => [r.node_path.slice(5), r.status]),
  )
  const ids = new Set([...nodes.map((n) => n.id), ...states.keys(), ...Object.keys(task.outputs)])
  const steps = Array.from(ids, (id) => {
    const node = nodes.find((n) => n.id === id),
      role = node && reviewer(node)
    const name = role
      ? role + (role === '明鉴' ? ' · 人物与情节' : ' · 文风与节奏')
      : node
        ? (labels[node.type] || node.type) + ' · ' + id
        : id
    const saved = Object.hasOwn(task.outputs, id)
    const status = saved
      ? task.outputs[id] === null
        ? 'skipped'
        : 'completed'
      : states.get(id) || 'pending'
    return { id, role, name, status, review: node?.type === 'review', saved }
  })
  const remaining = steps.filter((s) => !s.saved)
  const failed = remaining.filter((s) => s.status === 'failed').map((s) => s.role || s.name)
  return {
    steps,
    failed,
    single: remaining.length === 1 && failed.length === 1 ? remaining[0].role : undefined,
  }
}
export function outputText(value: unknown, review: boolean): string {
  if (review) {
    let rows = value
    if (typeof value === 'string') {
      try {
        rows = JSON.parse(value)
      } catch {
        return value
      }
    }
    if (
      Array.isArray(rows) &&
      rows.every((row) => typeof row?.comment === 'string' && row.comment.trim())
    ) {
      return (
        rows
          .map((row) =>
            [
              Number.isInteger(row.candidate_index)
                ? '第 ' + (row.candidate_index + 1) + ' 稿'
                : '',
              typeof row.check === 'string' ? row.check : '',
              row.comment,
            ]
              .filter(Boolean)
              .join(' · '),
          )
          .join('\n') || '未提出修改意见'
      )
    }
  }
  if (Array.isArray(value) && value.every((v) => typeof v === 'string'))
    return value.map((v, i) => '第 ' + (i + 1) + ' 稿\n' + v).join('\n\n')
  return typeof value === 'string' ? value : JSON.stringify(value, null, 2)
}
