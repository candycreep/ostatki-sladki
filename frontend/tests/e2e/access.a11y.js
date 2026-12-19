import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { login, choose } from './helpers'
async function audit(page) {
  const result = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  expect(
    result.violations.map((v) => [v.id, v.nodes.map((n) => [n.target, n.failureSummary])]),
  ).toEqual([])
}
test('catalog, address, offer, login and bookings meet automated WCAG A/AA checks', async ({
  page,
}) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Сытные пирожки' })).toBeVisible()
  await audit(page)
  await page.getByRole('button', { name: /Омск, ул. Ленина/ }).click()
  await audit(page)
  await page.keyboard.press('Escape')
  await choose(page, 'Сытные пирожки')
  await audit(page)
  await page.getByRole('link', { name: 'Войти и забронировать' }).click()
  await expect(page.getByLabel('Электронная почта')).toBeVisible()
  await audit(page)
  await login(page)
  await expect(page.getByRole('button', { name: /Забронировать за/ })).toBeVisible()
  await audit(page)
  await page.getByRole('link', { name: 'Мои брони', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Мои брони' })).toBeVisible()
  await audit(page)
})
test('bakery publication form is accessible', async ({ page }) => {
  await page.goto('/login')
  await login(page, 'admin@kolosok.example.com', 'kolosok-admin-dev-password')
  await page.getByRole('button', { name: 'Добавить набор' }).click()
  await audit(page)
  const date = new Date(Date.now() + 30 * 3600_000).toISOString().slice(0, 10)
  await page.getByLabel('День выдачи').fill(date)
  await page.getByLabel('Название').fill('Вечерняя выпечка')
  await page.getByLabel('Состав').fill('Круассан и булочка')
  await page.getByLabel(/Со скидкой/).fill('400')
  await page.getByRole('button', { name: 'Опубликовать' }).click()
  await expect(page.getByText('Сниженная цена меньше обычной')).toBeVisible()
  await expect(page.getByLabel('Название')).toHaveValue('Вечерняя выпечка')
  await expect(page.getByRole('alert')).toContainText('Код обращения')
  await page.getByLabel(/Со скидкой/).fill('175')
  await page.getByRole('button', { name: 'Опубликовать' }).click()
  await expect(page.getByRole('heading', { name: 'Вечерняя выпечка' }).first()).toBeVisible()
  await expect(page.getByText('Набор опубликован')).toBeVisible()
})

test('mobile layout exposes filters and keeps the page within the viewport', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Масляные круассаны' })).toBeVisible()
  await page.getByRole('button', { name: 'Хлеб', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Хлеб на закваске' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await audit(page)
})
