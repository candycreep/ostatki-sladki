import { ref, shallowRef, onScopeDispose } from 'vue'
export function useLoad(get) {
  const data = shallowRef(null),
    pending = ref(false),
    error = shallowRef(null)
  let last = 0
  onScopeDispose(() => {
    last++
  })
  async function load() {
    const current = ++last
    pending.value = true
    error.value = null
    try {
      const result = await get()
      if (current === last) data.value = result
    } catch (e) {
      if (current === last) error.value = e
    } finally {
      if (current === last) pending.value = false
    }
  }
  return { data, pending, error, load }
}
export function useSubmit(send) {
  const busy = ref(false),
    error = shallowRef(null)
  let previous, key
  async function submit(body) {
    if (busy.value) return
    busy.value = true
    error.value = null
    try {
      const serialized = JSON.stringify(body)
      if (!key || previous !== serialized) {
        key = crypto.randomUUID()
        previous = serialized
      }
      const response = await send(body, key)
      key = null
      return response
    } catch (e) {
      error.value = e
    } finally {
      busy.value = false
    }
  }
  return { busy, error, submit }
}
