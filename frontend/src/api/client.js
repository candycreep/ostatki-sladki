import Ajv from 'ajv/dist/2020.js'
import formats from 'ajv-formats'
import schemas from './schemas.js'

const ajv = new Ajv({ strict: false, allErrors: true })
formats(ajv)
ajv.addSchema({ $id: 'urn:ostatki:api', $defs: schemas })
const messages = {
  'invalid-credentials': 'Проверьте почту и пароль.',
  'email-taken': 'Такая почта уже зарегистрирована.',
  'booking-closed': 'Бронь уже завершена.',
  'bookings-closed': 'Время бронирования закончилось.',
  'active-booking-exists': 'У вас уже есть бронь на этот набор.',
  'not-enough-bundles': 'Осталось меньше наборов. Измените количество.',
  'bundles-sold-out': 'Наборы закончились.',
  'place-not-found': 'Не удалось найти адрес, уточните улицу и дом.',
  'places-unavailable': 'Поиск адресов временно недоступен.',
  'validation-failed': 'Проверьте отмеченные поля.',
  'too-many-requests': 'Слишком много попыток. Подождите минуту.',
  forbidden: 'У этой учётной записи нет доступа.',
  'database-unavailable': 'База временно недоступна.',
  unauthorized: 'Войдите в свой аккаунт.',
  'token-expired': 'Войдите в аккаунт ещё раз.',
  'cancellation-too-late': 'Выдача уже началась. Отменить бронь нельзя.',
}
export class ApiError extends Error {
  constructor(message, options = {}) {
    super(message)
    Object.assign(this, options)
  }
}
export function validate(schema, body, requestId) {
  const check = ajv.getSchema('urn:ostatki:api#/$defs/' + schema)
  if (!check || !check(body))
    throw new ApiError('Сервер вернул данные в неожиданном формате.', {
      kind: 'contract',
      requestId,
    })
  return body
}
async function exchange(path, options) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), options.timeout ?? 8000)
  try {
    const headers = { Accept: 'application/json, application/problem+json' }
    if (options.token) headers.Authorization = 'Bearer ' + options.token
    if (options.key) headers['Idempotency-Key'] = options.key
    if (options.body !== undefined) headers['Content-Type'] = 'application/json'
    const response = await fetch('/api/v1' + path, {
      method: options.method || 'GET',
      body: JSON.stringify(options.body),
      headers,
      signal: controller.signal,
    })
    const text = await response.text()
    let data
    try {
      data = JSON.parse(text)
    } catch {
      data = null
    }
    const requestId = response.headers.get('X-Request-Id') || data?.request_id
    if (!response.ok) {
      const status = response.status
      if (response.headers.get('Content-Type')?.includes('application/problem+json'))
        validate('Problem', data, requestId)
      const kind = typeof data?.type === 'string' ? data.type.split('/').at(-1) : undefined
      const fields = Object.fromEntries(
        (Array.isArray(data?.errors) ? data.errors : []).map((e) => [e.field, e.message]),
      )
      const message =
        messages[kind] ||
        (status >= 500 ? 'Сервер недоступен.' : data?.title || 'Не удалось выполнить запрос.')
      throw new ApiError(message, {
        status,
        requestId,
        kind,
        fields,
        retry: status >= 500 || status === 429,
      })
    }
    if (response.status === 204 && !options.schema) return null
    return validate(options.schema, data, requestId)
  } catch (error) {
    if (error instanceof ApiError) throw error
    throw new ApiError(
      controller.signal.aborted ? 'Сервер не ответил вовремя.' : 'Нет связи с сервером.',
      { retry: true, kind: 'network' },
    )
  } finally {
    clearTimeout(timer)
  }
}

export async function request(path, options = {}, auth, retried = false) {
  const token = auth?.access
  const session = auth?.session()
  try {
    return await exchange(path, { ...options, token })
  } catch (error) {
    if (!auth || error.status !== 401 || retried) throw error
    // A delayed 401 must never replay a write under a different account.
    if (auth.session() !== session) throw error
    if (auth.access === token) await auth.refresh()
    if (!auth.access || auth.session() !== session) throw error
    return request(path, options, auth, true)
  }
}
