import { mount, RouterLinkStub } from '@vue/test-utils'
import { describe, it, expect } from 'vitest'
import AsyncBoundary from '../../src/components/AsyncBoundary.vue'
import ErrorNotice from '../../src/components/ErrorNotice.vue'
import OfferCard from '../../src/components/OfferCard.vue'

const offer = {
  id: '1',
  title: 'Круассаны',
  bakery: { name: 'Колосок' },
  regular_price_kopecks: 40000,
  reduced_price_kopecks: 20000,
  remaining: 2,
  pickup_starts_at: '2030-10-14T18:00:00+06:00',
  pickup_ends_at: '2030-10-14T19:00:00+06:00',
}
const success = 'Здесь наборы'
const boundary = (props) =>
  mount(AsyncBoundary, { props, slots: { default: success, empty: 'Все пекарни' } })
describe('async state', () => {
  it('announces loading', () =>
    expect(boundary({ pending: true }).get('[role=status]').text()).toContain('Загружаем'))
  it('hides stale data while loading', () =>
    expect(boundary({ pending: true }).text()).not.toContain(success))
  it('shows the action for an empty list', () =>
    expect(boundary({ empty: true }).text()).toBe('Все пекарни'))
  it('shows results', () => expect(boundary({}).text()).toBe(success))
  it('prioritises failure over empty', () =>
    expect(
      boundary({ empty: true, error: { message: 'Сбой' } })
        .get('[role=alert]')
        .text(),
    ).toBe('Сбой'))
  it('requests a retry', async () => {
    const w = boundary({ error: { message: 'Сбой', retry: true } })
    await w.get('button').trigger('click')
    expect(w.emitted('retry')).toHaveLength(1)
  })
  it('does not retry invalid data', () =>
    expect(
      boundary({ error: { status: 422, message: 'Поле' } })
        .find('button')
        .exists(),
    ).toBe(false))
  it('prints request ID', () =>
    expect(
      mount(ErrorNotice, { props: { error: { requestId: 'rq-42', message: 'Ошибка' } } }).text(),
    ).toContain('rq-42'))
  it('escapes HTML', () =>
    expect(
      boundary({ error: { message: '<script>bad</script>' } })
        .find('script')
        .exists(),
    ).toBe(false))
})
describe('catalog card', () => {
  const card = (meters = 180) =>
    mount(OfferCard, {
      props: { offer, meters },
      global: { stubs: { RouterLink: RouterLinkStub } },
    })
  it('opens the offer', () =>
    expect(card().getComponent(RouterLinkStub).props('to')).toBe('/offers/1'))
  it('shows bundle name', () => expect(card().get('h3').text()).toBe('Круассаны'))
  it('shows discount', () => expect(card().text()).toContain('−50%'))
  it('shows price in roubles', () => expect(card().get('strong').text()).toBe('200 ₽'))
  it('keeps the original price', () => expect(card().get('s').text()).toBe('400 ₽'))
  it('shows remaining stock', () => expect(card().text()).toContain('2 шт.'))
  it('shows bakery', () => expect(card().text()).toContain('Колосок'))
  it('shows distance in metres', () => expect(card().text()).toContain('180 м'))
  it('shows kilometres', () => expect(card(2100).text()).toContain('2,1 км'))
  it('preserves the local pickup time', () => expect(card().text()).toContain('18:00–19:00'))
})
