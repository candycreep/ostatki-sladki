export const money = (kopecks) =>
  new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 }).format(kopecks / 100) + ' ₽'
export const distance = (m) =>
  m < 10
    ? 'Здесь'
    : m >= 1000
      ? (m / 1000).toLocaleString('ru-RU', { maximumFractionDigits: 1 }) + ' км'
      : m + ' м'
export const timeRange = (offer) =>
  offer.pickup_starts_at.slice(11, 16) + '–' + offer.pickup_ends_at.slice(11, 16)
export const omskDate = (when = Date.now()) =>
  new Date(when + 6 * 3600000).toISOString().slice(0, 10)
export function dateLabel(iso) {
  if (iso.slice(0, 10) === omskDate()) return 'Сегодня'
  if (iso.slice(0, 10) === omskDate(Date.now() + 86400000)) return 'Завтра'
  return new Date(iso.slice(0, 10) + 'T12:00:00Z').toLocaleDateString('ru-RU', {
    day: 'numeric',
    month: 'long',
    timeZone: 'Asia/Omsk',
  })
}
export const statuses = {
  created: 'Забронировано',
  issued: 'Выдано',
  cancelled_by_buyer: 'Отменено',
  cancelled_by_bakery: 'Отменено пекарней',
  not_collected: 'Не забрано',
}
export function photo(title) {
  const patterns = [
    /круасс|слоён/i,
    /хлеб|батон|багет/i,
    /синабон|кориц|булоч/i,
    /ягод|фрукт|слойк|датск/i,
    /пирог|пирожк|киш/i,
    /печен|шокол|брауни/i,
  ]
  return Math.max(
    0,
    patterns.findIndex((rule) => rule.test(title)),
  )
}
