// @vitest-environment node
import { it, expect } from 'vitest'
import { randomUUID } from 'node:crypto'
import { validate } from '../../src/api/client'

const base = process.env.TEST_WEB_URL
it.skipIf(!base)('reads a real booking and its display details through nginx', async () => {
  const credentials = { email: 'contract-' + randomUUID() + '@example.org', password: randomUUID() }
  const call = async (path, schema, body, token) => {
    const response = await fetch(base + '/api/v1' + path, {
      method: body ? 'POST' : 'GET',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: 'Bearer ' + token } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    })
    expect(response.ok, path + ' returned ' + response.status).toBe(true)
    return validate(schema, await response.json())
  }
  await call('/accounts', 'Account', credentials)
  const pair = await call('/auth/tokens', 'TokenPair', credentials)
  const { access_token } = await call('/auth/tokens/refresh', 'TokenPair', {
    refresh_token: pair.refresh_token,
  })
  const user = await call('/accounts/current', 'CurrentAccount', null, access_token)
  expect(user.role).toBe('buyer')
  const { items } = await call('/offers?lat=54.985&lon=73.367', 'OfferList')
  const { offer } = items.find((item) => item.offer.title === 'Ягодные слойки')
  expect(Date.parse(offer.booking_closes_at)).toBeLessThan(Date.parse(offer.pickup_ends_at))
  const created = await call(
    '/bookings',
    'Booking',
    { offer_id: offer.id, bundle_count: 1 },
    access_token,
  )
  const list = await call('/bookings', 'BookingPage', null, access_token)
  expect(list.items).toHaveLength(1)
  for (const booking of [created, list.items[0]]) {
    expect(booking.offer_title).toBe(offer.title)
    expect(booking.unit_price_kopecks).toBe(offer.reduced_price_kopecks)
    expect(booking.bakery_name).toBe(offer.bakery.name)
    expect(booking.pickup_address).toBe(offer.bakery.address)
    expect(booking.pickup_code).toMatch(/^[A-Z2-9]{6}$/)
  }
  expect(Date.parse(created.pickup_starts_at)).toBeGreaterThan(Date.now())
  const cancelled = await call(
    '/bookings/' + created.id + '/cancellation',
    'Booking',
    {},
    access_token,
  )
  expect(cancelled.status).toBe('cancelled_by_buyer')
})
