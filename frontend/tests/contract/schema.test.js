// @vitest-environment node
import { readFileSync } from 'node:fs'
import { parse } from 'yaml'
import { it, expect } from 'vitest'
import { validate } from '../../src/api/client'
const source = parse(readFileSync('../docs/api/openapi.yaml', 'utf8'))
const examples = source.components.examples
const booking = examples.CreatedBooking.value
const offer = examples.Offer.value
it('validates nested lists and allows future states', () => {
  expect(
    validate('BookingPage', { items: [{ ...booking, status: 'new-state' }], next_cursor: null })
      .items,
  ).toHaveLength(1)
  expect(
    validate('OfferList', { items: [{ offer: { ...offer, status: 'new-state' }, distance_m: 10 }] })
      .items,
  ).toHaveLength(1)
})
it('detects a required field renamed in a server response', () => {
  const { status, ...rest } = booking
  expect(() => validate('Booking', { ...rest, state: status })).toThrow('неожиданном формате')
})
it('checks the optional properties the buyer actually needs', () => {
  const properties = source.components.schemas.Booking.properties
  for (const name of [
    'offer_title',
    'pickup_address',
    'unit_price_kopecks',
    'bakery_name',
    'cancellation_reason',
  ])
    expect(properties).toHaveProperty(name)
})
it('keeps the customer operations in the contract', () => {
  for (const path of [
    '/v1/offers',
    '/v1/offers/{offer_id}',
    '/v1/bookings',
    '/v1/bookings/{booking_id}/cancellation',
    '/v1/auth/tokens',
    '/v1/auth/tokens/refresh',
    '/v1/auth/tokens/current',
    '/v1/accounts/current',
    '/v1/accounts',
    '/v1/places',
    '/v1/bakeries/{bakery_id}/pickups',
    '/v1/bakeries/{bakery_id}/bookings',
    '/v1/bakeries/{bakery_id}/offers',
    '/v1/bakeries/{bakery_id}/bookings/{booking_id}/cancellation',
  ])
    expect(source.paths[path]).toBeDefined()
})
