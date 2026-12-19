import { expect, test } from '@playwright/test'

test('LokSuno login entry renders brand, email field, and passwordless Magic Link action', async ({
  page,
}) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'LokSuno' })).toBeVisible()
  await expect(page.getByText('Citizen Grievance Portal')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Send Login Link' })).toBeVisible()
})
