import { expect } from '@playwright/test'
export async function login(page, email = 'buyer1@example.com', password = 'buyer1-dev-password') {
  await page.getByLabel('Электронная почта').fill(email)
  await page.getByLabel('Пароль', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Войти', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Выйти' })).toBeVisible()
}
export async function choose(page, title = 'Масляные круассаны') {
  await page.goto('/')
  await page.getByRole('link', { name: new RegExp(title) }).click()
  await expect(page.getByRole('heading', { name: title })).toBeVisible()
}
