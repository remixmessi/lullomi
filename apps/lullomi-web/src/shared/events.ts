import { prefix, Problem } from './http'
export interface Frame {
  id: number
  type: string
  payload: { generation: number; data: Record<string, unknown> }
}
export function parseFrames(buffer: string, last: number) {
  const chunks = buffer.split(/\r?\n\r?\n/),
    rest = chunks.pop()!,
    events: Frame[] = []
  for (const chunk of chunks) {
    const id = Number(chunk.match(/^id: *(\d+)/m)?.[1])
    if (!Number.isSafeInteger(id) || id <= last) continue
    const type = chunk.match(/^event: *([^\r\n]+)/m)?.[1] || 'message'
    const data = chunk.match(/^data: *(.*)/m)?.[1]
    if (!data) continue
    events.push({ id, type, payload: JSON.parse(data) })
    last = id
  }
  return { rest, last, events }
}
// Reconnect only the reader. The mutation which started this job must never be replayed here.
export function follow(
  path: string,
  refresh: () => Promise<boolean>,
  onFrame?: (event: Frame) => void,
  snapshotSeq?: () => number,
) {
  const controller = new AbortController()
  let seq = snapshotSeq?.() ?? 0,
    timer = 0
  const { signal } = controller
  async function connect() {
    let again = true
    const stream = new AbortController()
    const close = () => stream.abort()
    signal.addEventListener('abort', close, { once: true })
    let timeout = 0
    const heartbeat = () => {
      clearTimeout(timeout)
      timeout = window.setTimeout(close, 30000)
    }
    heartbeat()
    try {
      const response = await fetch(prefix + path + '/events', {
        headers: {
          'Last-Event-ID': String(Math.max(seq, snapshotSeq?.() ?? 0)),
        },
        signal: stream.signal,
        cache: 'no-store',
      })
      if (response.status === 401) {
        window.dispatchEvent(new Event('expired'))
        again = false
        return
      }
      if (!response.ok || !response.body) {
        again = await refresh()
        return
      }
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
      let pending = ''
      try {
        while (!signal.aborted) {
          const { done, value } = await reader.read()
          if (done || signal.aborted) break
          heartbeat()
          const parsed = parseFrames(pending + value, Math.max(seq, snapshotSeq?.() ?? 0))
          pending = parsed.rest
          seq = parsed.last
          for (const event of parsed.events) onFrame?.(event)
          if (parsed.events.some((e) => e.type !== 'delta') && !(await refresh())) {
            again = false
            return
          }
        }
      } finally {
        await reader.cancel()
      }
      if (!signal.aborted) again = await refresh()
    } catch (e) {
      if (e instanceof Problem && e.status < 500) again = false
      else if (snapshotSeq && !signal.aborted) again = await refresh().catch(() => true)
    } finally {
      clearTimeout(timeout)
      signal.removeEventListener('abort', close)
      if (again && !signal.aborted) timer = window.setTimeout(connect, 1800)
    }
  }
  void connect()
  return () => {
    controller.abort()
    clearTimeout(timer)
  }
}
