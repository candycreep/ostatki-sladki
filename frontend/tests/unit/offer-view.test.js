import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { offer } from '../../src/api/operations'
import OfferView from '../../src/views/OfferView.vue'

vi.mock('vue-router', () => ({ useRoute: () => ({ params: { id: '1' }, path: '/offers/1' }) }))
vi.mock('../../src/api/operations', async (original) => ({ ...(await original()), offer: vi.fn() }))

const card = {
  id: '1',
  title: 'Круассаны',
  contents: 'Два круассана',
  bakery: { name: 'Колосок', address: 'Омск, ул. Ленина, 10' },
  regular_price_kopecks: 40000,
  reduced_price_kopecks: 20000,
  remaining: 2,
  pickup_starts_at: '2030-10-14T18:00:00+06:00',
  pickup_ends_at: '2030-10-14T19:00:00+06:00',
  status: 'active',
}
// Not 15 minutes before the end on purpose: the page must follow the server, not its own rule
const closing = { ...card, booking_closes_at: '2030-10-14T18:30:00+06:00' }

async function textAt(time, item) {
  vi.setSystemTime(`2030-10-14T${time}+06:00`)
  offer.mockResolvedValue(item)
  const page = mount(OfferView, {
    global: { plugins: [createPinia()], stubs: { RouterLink: RouterLinkStub } },
  })
  await flushPromises()
  const text = page.text()
  page.unmount()
  return text
}

describe('end of booking on the offer page', () => {
  beforeEach(() => vi.useFakeTimers({ toFake: ['Date'] }))
  afterEach(() => vi.useRealTimers())

  it('shows the Omsk time from the server and accepts bookings before it', async () => {
    const text = await textAt('18:29:59', closing)
    expect(text).toContain('Бронь до 18:30')
    expect(text).toContain('Войти и забронировать')
  })
  it('closes exactly at the moment from the server', async () => {
    const text = await textAt('18:30:00', closing)
    expect(text).toContain('Приём броней закрыт')
    expect(text).not.toContain('Войти и забронировать')
    expect(text).not.toContain('Бронь до')
  })
  it('keeps the former 15 minute rule for an answer without the field', async () => {
    const before = await textAt('18:44:59', card)
    expect(before).toContain('Войти и забронировать')
    expect(before).not.toContain('Бронь до')
    expect(await textAt('18:45:00', card)).toContain('Приём броней закрыт')
  })
})
