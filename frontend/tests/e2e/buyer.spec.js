import { test, expect } from '@playwright/test'
import { choose, login } from './helpers'

async function focusByTab(page, target) {
  await expect(target).toBeVisible()
  for (let i = 0; i < 30; i++) {
    if (await target.evaluate((el) => el === document.activeElement)) {
      await expect(target).not.toHaveCSS('outline-style', 'none')
      return
    }
    await page.keyboard.press('Tab')
  }
  throw new Error('Unreachable by keyboard: ' + target)
}

test('buyer books by keyboard, reloads the page and cancels before pickup', async ({ page }) => {
  await page.goto('/')
  await focusByTab(page, page.getByRole('link', { name: /Масляные круассаны/ }))
  await page.keyboard.press('Enter')
  await focusByTab(page, page.getByRole('link', { name: 'Войти и забронировать' }))
  await page.keyboard.press('Enter')
  await focusByTab(page, page.getByLabel('Электронная почта'))
  await page.keyboard.type('buyer1@example.com')
  await page.keyboard.press('Tab')
  await expect(page.getByLabel('Пароль', { exact: true })).toBeFocused()
  await page.keyboard.type('buyer1-dev-password')
  await page.keyboard.press('Enter')
  await focusByTab(page, page.getByRole('button', { name: /Забронировать за/ }))
  const result = page.waitForResponse(
    (r) => r.url().endsWith('/v1/bookings') && r.request().method() === 'POST',
  )
  await page.keyboard.press('Enter')
  const body = await (await result).json()
  expect(body.offer_title).toBe('Масляные круассаны')
  expect(body.pickup_address).toContain('Ленина')
  expect(body.unit_price_kopecks).toBe(24000)
  await expect(page.getByText(body.pickup_code, { exact: true })).toBeVisible()
  await expect(page.getByRole('status').filter({ hasText: 'Бронь оформлена' })).toBeFocused()
  await focusByTab(page, page.getByRole('link', { name: 'Перейти в мои брони' }))
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Мои брони' })).toBeVisible()
  await page.reload()
  const card = page.getByRole('article').filter({ hasText: body.pickup_code })
  await expect(card).toContainText(body.offer_title)
  expect(Date.parse(body.pickup_starts_at)).toBeGreaterThan(Date.now())
  page.once('dialog', (dialog) => dialog.accept())
  await card.getByRole('button', { name: 'Отменить бронь' }).click()
  await expect(page.getByText('Бронь отменена', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Выйти' }).click()
  await expect(page.getByRole('link', { name: 'Войти', exact: true })).toBeVisible()
})
test('lost response and double click produce one booking with a stable key', async ({ page }) => {
  await choose(page, 'Хлеб на закваске')
  await page.getByRole('link', { name: 'Войти и забронировать' }).click()
  await login(page, 'buyer2@example.com', 'buyer2-dev-password')
  const submissions = []
  await page.route('**/api/v1/bookings', async (route) => {
    if (route.request().method() !== 'POST') return route.continue()
    const response = await route.fetch()
    submissions.push({
      key: route.request().headers()['idempotency-key'],
      status: response.status(),
      id: (await response.json()).id,
    })
    if (submissions.length === 1) return route.abort('failed')
    await route.fulfill({ response })
  })
  await page.getByRole('button', { name: /Забронировать за/ }).dblclick()
  await page.getByRole('button', { name: 'Повторить' }).click()
  await expect(page.getByRole('heading', { name: 'Бронь оформлена' })).toBeVisible()
  expect(submissions).toHaveLength(2)
  expect(submissions.map((item) => item.status)).toEqual([201, 200])
  expect(submissions[0].key).toBeTruthy()
  expect(submissions[1].key).toBe(submissions[0].key)
  expect(submissions[1].id).toBe(submissions[0].id)
  // A fresh form has a new key. Now the business conflict must be visible.
  await page.reload()
  await page.getByRole('button', { name: /Забронировать за/ }).click()
  await expect(page.getByRole('alert')).toContainText('У вас уже есть бронь')
  await expect(page.getByRole('alert')).toContainText('Код обращения')
  await expect(page.getByRole('button', { name: 'Повторить' })).toHaveCount(0)
  expect(submissions[2].key).not.toBe(submissions[0].key)
  expect(submissions[2].status).toBe(409)
})
test('a broken required field is reported instead of an empty list', async ({ page }) => {
  await page.route('**/api/v1/offers?*', async (route) => {
    const response = await route.fetch()
    const payload = await response.json()
    const item = payload.items[0].offer
    item.state = item.status
    delete item.status
    await route.fulfill({ response, json: payload })
  })
  await page.goto('/')
  await expect(page.getByRole('alert')).toContainText('неожиданном формате')
  await expect(page.getByRole('alert')).toContainText('Код обращения')
})
test('proxy failure can be retried and empty results have an action', async ({ page }) => {
  await page.route(
    '**/api/v1/offers?*',
    (route) => route.fulfill({ status: 502, body: '<html></html>' }),
    { times: 1 },
  )
  await page.goto('/')
  await expect(page.getByRole('alert')).toContainText('Сервер недоступен')
  await page.getByRole('button', { name: 'Повторить' }).click()
  await expect(page.getByRole('heading', { name: 'Хлеб на закваске' })).toBeVisible()
  await page.getByRole('button', { name: /Омск, ул. Ленина/ }).click()
  await page.getByRole('button', { name: /пр. Мира/ }).click()
  await expect(page.getByText('Рядом пока ничего нет')).toBeVisible()
  await page.getByRole('button', { name: 'Посмотреть все наборы города' }).click()
  await expect(page.getByRole('heading', { name: 'Хлеб на закваске' })).toBeVisible()
})
