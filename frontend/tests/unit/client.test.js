import { it, expect, vi, beforeEach, afterEach } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useAuth } from '../../src/stores/auth'
import { request } from '../../src/api/client'
import { useSubmit } from '../../src/state'

const json = (data, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json', 'X-Request-Id': 'id-007' },
  })
const tokens = {
  access_token: 'new',
  refresh_token: 'rotated',
  token_type: 'Bearer',
  expires_in: 900,
}
beforeEach(() => {
  setActivePinia(createPinia())
  localStorage.clear()
  localStorage.setItem('ostatki.refresh', 'original')
  vi.stubGlobal('fetch', vi.fn())
})
afterEach(() => vi.unstubAllGlobals())

it('shares a single refresh and retries all three requests with the new token', async () => {
  const auth = useAuth()
  auth.access = 'old'
  fetch.mockImplementation(async (path, init) => {
    if (path.endsWith('/refresh')) return json(tokens)
    return init.headers.Authorization === 'Bearer new' ? json({ items: [] }) : json({}, 401)
  })
  const values = await Promise.all(
    [1, 2, 3].map(() => request('/offers', { schema: 'OfferList' }, auth)),
  )
  expect(values).toHaveLength(3)
  expect(fetch.mock.calls.filter(([p]) => p.endsWith('/refresh'))).toHaveLength(1)
  expect(localStorage.getItem('ostatki.refresh')).toBe('rotated')
})
it('keeps the credential if refresh fails offline', async () => {
  fetch.mockRejectedValue(new TypeError())
  await expect(useAuth().refresh()).rejects.toMatchObject({ retry: true })
  expect(localStorage.getItem('ostatki.refresh')).toBe('original')
})
it('discards an invalid refresh credential', async () => {
  fetch.mockResolvedValueOnce(json({}, 401))
  await expect(useAuth().refresh()).rejects.toMatchObject({ status: 401 })
  expect(localStorage.getItem('ostatki.refresh')).toBeNull()
})
it('stops after one retry', async () => {
  fetch
    .mockResolvedValueOnce(json({}, 401))
    .mockResolvedValueOnce(json(tokens))
    .mockResolvedValueOnce(json({}, 401))
  await expect(request('/bookings', {}, useAuth())).rejects.toMatchObject({ status: 401 })
  expect(fetch).toHaveBeenCalledTimes(3)
})
it('logs out locally even if the network is down', async () => {
  fetch.mockRejectedValue(new TypeError())
  const auth = useAuth()
  auth.access = 'old'
  await expect(auth.logout()).rejects.toMatchObject({ kind: 'network' })
  expect(auth.access).toBeNull()
  expect(localStorage.getItem('ostatki.refresh')).toBeNull()
})
it.each([502, 504])('maps the proxy response %i', async (status) => {
  fetch.mockResolvedValueOnce(new Response('<html/>', { status }))
  await expect(request('/offers')).rejects.toMatchObject({
    status,
    retry: true,
    message: 'Сервер недоступен.',
  })
})
it('shows field errors and request id', async () => {
  fetch.mockResolvedValueOnce(json({ errors: [{ field: 'email', message: 'Адрес' }] }, 422))
  await expect(request('/accounts')).rejects.toMatchObject({
    fields: { email: 'Адрес' },
    requestId: 'id-007',
    retry: false,
  })
})
it('reports a timed out request', async () => {
  fetch.mockImplementation(
    (_path, init) =>
      new Promise((_, reject) => init.signal.addEventListener('abort', () => reject(new Error()))),
  )
  await expect(request('/offers', { timeout: 1 })).rejects.toMatchObject({
    message: 'Сервер не ответил вовремя.',
  })
})
it('keeps the same key after a lost response and changes it for edited input', async () => {
  const send = vi.fn().mockRejectedValue(new Error())
  const form = useSubmit(send)
  await form.submit(1)
  await form.submit(1)
  await form.submit(2)
  expect(send.mock.calls[1][1]).toBe(send.mock.calls[0][1])
  expect(send.mock.calls[2][1]).not.toBe(send.mock.calls[0][1])
})
it('coalesces a double click while sending', async () => {
  const send = vi.fn().mockResolvedValue('ok')
  const form = useSubmit(send)
  await Promise.all([form.submit(1), form.submit(1)])
  expect(send).toHaveBeenCalledTimes(1)
})
it('does not replay a delayed booking under a new session', async () => {
  const auth = useAuth()
  auth.access = 'old'
  const pending = Promise.withResolvers()
  fetch
    .mockReturnValueOnce(pending.promise)
    .mockResolvedValueOnce(new Response(null, { status: 204 }))
  const booking = request('/bookings', { method: 'POST', body: { bundle_count: 1 } }, auth)
  await auth.logout()
  auth.access = 'another-user'
  pending.resolve(json({}, 401))
  await expect(booking).rejects.toMatchObject({ status: 401 })
  expect(fetch.mock.calls.filter(([path]) => path.endsWith('/bookings'))).toHaveLength(1)
})
it('does not restore a session after logout during token rotation', async () => {
  const auth = useAuth()
  const pending = Promise.withResolvers()
  fetch
    .mockReturnValueOnce(pending.promise)
    .mockResolvedValueOnce(new Response(null, { status: 204 }))
  const refreshing = auth.refresh()
  await auth.logout()
  pending.resolve(json(tokens))
  await refreshing
  expect(auth.access).toBeNull()
  expect(localStorage.getItem('ostatki.refresh')).toBeNull()
})
