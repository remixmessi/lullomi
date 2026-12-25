import { afterEach, expect, it, vi } from 'vitest'
import { follow, parseFrames } from '../src/shared/events'

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})
const frame = (id: number, text: string) =>
  'id: ' +
  id +
  '\r\nevent: delta\r\ndata: ' +
  JSON.stringify({ generation: 1, data: { text } }) +
  '\r\n\r\n'

it('跨包汉字、心跳和重放按序只显示一次', () => {
  const data = frame(4, '来信')
  const first = parseFrames(': heartbeat\n\n' + frame(3, '旧') + data.slice(0, -3), 3)
  expect(first.events).toEqual([])
  const last = parseFrames(first.rest + data.slice(-3) + data + frame(5, '到了'), first.last)
  expect(last.events.map((e) => e.payload.data.text)).toEqual(['来信', '到了'])
})

it('断线续读从最新快照继续，只重新订阅 SSE', async () => {
  vi.useFakeTimers()
  vi.stubGlobal('window', globalThis)
  const fetcher = vi
    .fn()
    .mockRejectedValueOnce(new TypeError('offline'))
    .mockResolvedValueOnce(new Response(frame(6, '旧') + frame(7, '新')))
  vi.stubGlobal('fetch', fetcher)
  let cursor = 4
  const received: string[] = []
  const stop = follow(
    '/chat',
    async () => {
      cursor = 6
      return fetcher.mock.calls.length < 2
    },
    (e) => received.push(String(e.payload.data.text)),
    () => cursor,
  )
  await vi.advanceTimersByTimeAsync(2000)
  expect(fetcher.mock.calls.map(([url, opts]) => [url, opts.headers['Last-Event-ID']])).toEqual([
    ['/api/v1/chat/events', '4'],
    ['/api/v1/chat/events', '6'],
  ])
  expect(received).toEqual(['新'])
  stop()
  await vi.advanceTimersByTimeAsync(40000)
  expect(fetcher).toHaveBeenCalledTimes(2)
})
