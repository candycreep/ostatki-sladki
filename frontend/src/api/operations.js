import { request } from './client.js'
import { useAuth } from '../stores/auth.js'
const post = (path, schema, body, key) =>
  request(path, { method: 'POST', schema, body, key }, useAuth())
export const nearby = (point, radius) => {
  const params = new URLSearchParams({ lat: point.lat, lon: point.lon, limit: 200 })
  if (radius) params.set('radius_m', radius)
  return request('/offers?' + params, { schema: 'OfferList' })
}
export const locate = (query) =>
  request('/places?query=' + encodeURIComponent(query), { schema: 'Place' })
export const offer = (id) => request('/offers/' + encodeURIComponent(id), { schema: 'Offer' })
export const reserve = (offer_id, bundle_count, key) =>
  post('/bookings', 'Booking', { offer_id, bundle_count }, key)
export const cancel = (id) => post('/bookings/' + id + '/cancellation', 'Booking')
export const bookings = (cursor) =>
  request(
    '/bookings' + (cursor ? '?cursor=' + encodeURIComponent(cursor) : ''),
    { schema: 'BookingPage' },
    useAuth(),
  )
const bakery = () => '/bakeries/' + useAuth().user.bakery.id
export const day = (date) =>
  request(bakery() + '/bookings?date=' + date, { schema: 'BakeryDay' }, useAuth())
export const issue = (pickup_code) => post(bakery() + '/pickups', 'Pickup', { pickup_code })
export const publish = (body, key) => post(bakery() + '/offers', 'Offer', body, key)
export const withdraw = (id, reason) =>
  post(bakery() + '/bookings/' + id + '/cancellation', 'Withdrawal', { reason })
