import { computed, onMounted, ref } from 'vue'
import { api, useAction, type S } from '../../shared/http'

export function usePlanningModels() {
  const { run, busy: loading, error } = useAction()
  const links = ref<S['ConnectionInfo'][]>([])
  const model = ref('')
  const accountAllowed = ref(true)
  const connections = computed(() =>
    links.value.flatMap((connection) =>
      connection.profiles.map((profile) => ({ profile, connection })),
    ),
  )
  const target = computed(() => connections.value.find((t) => t.profile.id === model.value))
  const authorized = (c: S['ConnectionInfo']) => c.authorized_version === c.endpoint_version
  const issue = computed(() => {
    if (loading.value) return '正在读取模型…'
    if (error.value) return error.value
    if (!accountAllowed.value) return '账号已关闭外发，请在个人空间开启后刷新模型。'
    if (!target.value) return '请先配置策划模型，再回到这里刷新。'
    if (!authorized(target.value.connection)) return '模型地址尚未授权，请核对地址并重新授权。'
    return ''
  })
  function reload() {
    return run(async () => {
      const [data, author] = await Promise.all([
        api<S['ConnectionInfoPage']>('/connections'),
        api<S['AuthorProfile']>('/me'),
      ])
      links.value = data.items
      accountAllowed.value = author.preferences.external_allowed !== false
      if (!target.value) {
        const available = connections.value.find((t) => authorized(t.connection))
        model.value = (available ?? connections.value[0])?.profile.id || ''
      }
    })
  }
  onMounted(reload)
  return { model, connections, target, issue, loading, reload, accountAllowed }
}
