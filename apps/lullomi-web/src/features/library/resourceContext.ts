export function resolveResourceBook(
  requested: unknown,
  ids: string[],
  current: string,
  ready: boolean,
) {
  if (requested !== undefined) {
    if (typeof requested === 'string' && ids.includes(requested))
      return { id: requested, error: '' }
    return {
      id: '',
      error: ready ? '链接中的作品已失效，未选择授权目标。' : '',
    }
  }
  return { id: ids.includes(current) ? current : ids[0] || '', error: '' }
}
