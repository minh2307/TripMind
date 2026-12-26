import { emptyGoldReport, expect, fulfillApi, test, tripId } from './fixtures';

test('steward submits a correction and sees queued replay', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('tripmind_token', 'admin-fixture-token'));
  await page.route('**/api/v1/auth/me', route => fulfillApi(route, {
    id: tripId, email: 'admin@example.test', role: 'DATA_ADMIN', display_name: 'Steward',
  }));
  await page.route('**/api/v1/analytics/coverage/gold?**', route => fulfillApi(route, emptyGoldReport));
  await page.route('**/ready', route => fulfillApi(route, { status: 'ready' }));
  await page.route('**/api/v1/pipeline-runs?*', route => fulfillApi(route, { items: [] }));
  let reviewed = false;
  await page.route('**/api/v1/quarantine?*', route => fulfillApi(route, { items: reviewed ? [] : [{
    quarantine_id: tripId, source_name: 'OSM', failure_reason: 'MISSING_COORDINATES',
  }] }));
  await page.route(`**/api/v1/quarantine/${tripId}/resolve`, async route => {
    expect(route.request().postDataJSON()).toMatchObject({
      resolution: 'APPROVED_REPLAY', corrected_payload: { latitude: 16.06, longitude: 108.22 },
    });
    reviewed = true;
    await fulfillApi(route, { status: 'APPROVED_REPLAY', resolution: 'APPROVED_REPLAY', quarantine_id: tripId });
  });
  await page.goto('/data-portal');
  await page.getByLabel('Dữ liệu đã xác minh (JSON)').fill('{"latitude":16.06,"longitude":108.22}');
  await page.getByRole('button', { name: 'Duyệt & Replay' }).click();
  await expect(page.getByText(/Đã xếp hàng kiểm định lại/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Duyệt & Replay' })).toHaveCount(0);
});
