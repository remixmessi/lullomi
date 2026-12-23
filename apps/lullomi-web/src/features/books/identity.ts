export const languages = {
  'zh-Hans': '简体中文',
  'zh-Hant': '繁體中文',
  en: 'English',
  ja: '日本語',
  ko: '한국어',
} as const
export const serialStates = { active: '连载中', paused: '暂停连载', completed: '已完本' } as const
export const coverData = (value?: string | null) => value?.split(',')[1] ?? value
