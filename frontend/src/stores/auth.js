import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { request, ApiError } from '../api/client.js'

const key = 'ostatki.refresh'
export const useAuth = defineStore('auth', () => {
  const access = ref(null)
  const user = ref(null)
  const ready = ref(false)
  const problem = ref(null)
  const staff = computed(() =>
    Boolean(user.value?.bakery && ['admin', 'seller'].includes(user.value.role)),
  )
  let refreshing = null
  let epoch = 0
  const session = () => epoch
  function forget() {
    epoch++
    access.value = null
    user.value = null
    localStorage.removeItem(key)
    refreshing = null
    problem.value = null
  }
  function remember(pair) {
    localStorage.setItem(key, pair.refresh_token)
    access.value = pair.access_token
  }
  function refresh() {
    if (refreshing) return refreshing
    const refresh_token = localStorage.getItem(key)
    if (!refresh_token) {
      forget()
      throw new ApiError('Войдите в свой аккаунт.', { status: 401 })
    }
    const attempt = epoch
    refreshing = request('/auth/tokens/refresh', {
      method: 'POST',
      schema: 'TokenPair',
      body: { refresh_token },
    })
      .then((pair) => {
        if (attempt === epoch) remember(pair)
      })
      .catch((error) => {
        if (attempt === epoch && error.status === 401) forget()
        throw error
      })
      .finally(() => {
        if (attempt === epoch) refreshing = null
      })
    return refreshing
  }
  async function profile() {
    const current = epoch
    const data = await request('/accounts/current', { schema: 'CurrentAccount' }, useAuth())
    if (current === epoch) user.value = data
  }
  async function restore() {
    problem.value = null
    try {
      if (localStorage.getItem(key)) {
        if (!access.value) await refresh()
        await profile()
      }
    } catch (error) {
      if (error.status === 401) forget()
      else problem.value = error
    } finally {
      ready.value = true
    }
  }
  async function login(email, password, register) {
    const body = { email, password }
    if (register) await request('/accounts', { method: 'POST', body, schema: 'Account' })
    const pair = await request('/auth/tokens', { method: 'POST', body, schema: 'TokenPair' })
    forget()
    remember(pair)
    await profile()
  }
  async function logout() {
    try {
      await request('/auth/tokens/current', { method: 'DELETE' }, useAuth())
    } finally {
      forget()
    }
  }
  return { access, user, staff, ready, problem, refresh, restore, login, logout, session }
})
