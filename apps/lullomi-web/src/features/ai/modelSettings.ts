import type { S } from '../../shared/http'

export type Settings = Required<S['ModelSettings']>
export const levels = ['off', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'] as const
export const limits = [
  {
    key: 'context_window',
    label: '上下文窗口',
    presets: [
      ['200k', 200000],
      ['400k', 400000],
      ['1M', 1000000],
      ['1Mi', 1048576],
      ['1.05M', 1050000],
    ],
  },
  {
    key: 'max_tokens',
    label: '最大输出',
    presets: [
      ['8Ki', 8192],
      ['64k', 64000],
      ['64Ki', 65536],
      ['128k', 128000],
      ['384Ki', 393216],
    ],
  },
] as const

export function newSettings(value?: S['ModelSettings']): Settings {
  return {
    alias: '',
    context_window: null,
    max_tokens: null,
    default_thinking_level: null,
    thinking_protocol: 'legacy',
    reasoning_effort: 'auto',
    supports_images: false,
    supports_documents: false,
    available_for_subagents: false,
    native_web_search: false,
    fast_mode: false,
    allow_empty_thinking_signature: false,
    ...value,
    thinking_levels: [...(value?.thinking_levels ?? [])],
  }
}
export function changed(value: Settings, original?: S['ModelSettings']) {
  return JSON.stringify(value) !== JSON.stringify(newSettings(original))
}
export function settingsError(s: Settings, protocol: string) {
  if (
    [s.max_tokens, s.context_window].some(
      (n) => n !== null && (!Number.isInteger(n) || n <= 0 || n > 2147483647),
    )
  )
    return '请输入 1 到 2147483647 之间的整数，或留空。'
  if (s.max_tokens && s.context_window && s.max_tokens >= s.context_window)
    return '最大输出须小于上下文窗口。'
  if (
    protocol === 'anthropic_messages' &&
    s.thinking_protocol === 'legacy' &&
    s.default_thinking_level &&
    !['off', 'omit'].includes(s.default_thinking_level) &&
    s.max_tokens &&
    s.max_tokens <= 1024
  )
    return '标准思考的最大输出须超过 1024。'
  if (Array.from(s.alias.trim()).length > 60) return '别名最多 60 个字符。'
  return ''
}
