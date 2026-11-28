import assert from 'node:assert/strict';
import { chromium } from 'playwright';

const base = process.env.DOCS_ORIGIN ?? 'http://127.0.0.1:4173';
const reducedMotion = process.env.REDUCED_MOTION ?? 'reduce';
assert.ok(['reduce', 'no-preference'].includes(reducedMotion), 'Use REDUCED_MOTION=reduce or no-preference');
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });

async function tabTo(page, item) {
  for (let attempt = 0; attempt < 30; attempt++) {
    await page.keyboard.press('Tab');
    if (await item.evaluate((element) => element.matches(':focus-visible'))) return;
  }
  throw new Error('Tab navigation did not reach the requested diagram item');
}

async function waitForStyle(item, property, value) {
  await item.page().waitForFunction(({ element, property, value }) =>
    getComputedStyle(element)[property] === value,
  { element: await item.elementHandle(), property, value });
}

try {
  const page = await browser.newPage({ viewport: { width: 1280, height: 1600 }, reducedMotion });
  page.setDefaultTimeout(7000);
  await page.goto(new URL('/docs/features/finding/components/', base).href);

  const region = page.getByRole('region', { name: 'API에서 서비스까지', exact: true });
  const handler = region.locator('.react-flow__node[data-id="platform.platform_api.detail_handler"]');
  const edge = region.locator('.react-flow__edge[data-id="1nbvfj8"]');
  const label = region.locator('.likec4-edge-label[data-edge-id="1nbvfj8"]');
  const pane = region.locator('.react-flow__pane');
  const viewport = region.locator('.react-flow__viewport');
  const details = region.getByRole('button', { name: 'browse relationships', exact: true });

  await label.waitFor({ state: 'visible' });
  await region.locator('[data-hub-likec4-highlight]').waitFor({ state: 'attached' });
  await page.locator('#api에서-데이터베이스까지').evaluate((heading) =>
    heading.scrollIntoView({ block: 'start', behavior: 'instant' }));
  await page.mouse.move(1100, 100);
  const edgePoint = await edge.locator('.react-flow__edge-path').last().evaluate((path) => {
    const point = path.getPointAtLength(path.getTotalLength() * 0.2).matrixTransform(path.getScreenCTM());
    return { x: point.x, y: point.y };
  });
  await page.mouse.move(edgePoint.x, edgePoint.y);
  await waitForStyle(edge, 'filter', 'none');
  await waitForStyle(handler, 'filter', 'saturate(0.2)');
  // The initial upstream hover preview opens after 800 ms.
  await page.waitForTimeout(1050);
  assert.equal(await details.isVisible(), false, 'arrow hover exposed details');
  await page.mouse.move(1100, 100);
  await label.hover();
  await waitForStyle(handler, 'filter', 'saturate(0.2)');
  await page.waitForTimeout(1050);
  assert.equal(await details.isVisible(), false, 'label hover exposed details');
  await label.click();
  await details.waitFor({ state: 'visible' });
  await pane.click({ position: { x: 20, y: 100 } });
  await details.waitFor({ state: 'hidden' });

  await page.mouse.move(1100, 100);
  await region.locator('.react-flow').evaluate((flow) => flow.focus({ preventScroll: true }));
  await tabTo(page, edge);
  await page.keyboard.press('Enter');
  await details.waitFor({ state: 'visible' });
  await pane.click({ position: { x: 20, y: 100 } });
  await details.waitFor({ state: 'hidden' });

  await page.mouse.move(1100, 100);
  await region.locator('.react-flow').evaluate((flow) => flow.focus({ preventScroll: true }));
  await tabTo(page, handler);
  await waitForStyle(handler, 'filter', 'none');
  await waitForStyle(edge, 'filter', 'saturate(0.2)');
  await label.hover();
  await waitForStyle(handler, 'filter', 'saturate(0.2)');
  await waitForStyle(edge, 'filter', 'none');
  assert.ok(await handler.evaluate((element) => element.matches(':focus-visible')));
  await page.mouse.move(1100, 100);
  await waitForStyle(handler, 'filter', 'none');
  await waitForStyle(edge, 'filter', 'saturate(0.2)');
  await page.keyboard.press('Tab');
  const nextHandler = region.locator('.react-flow__node[data-id="platform.platform_api.patch_handler"]');
  assert.ok(await nextHandler.evaluate((element) => element.matches(':focus-visible')));
  await waitForStyle(handler, 'filter', 'saturate(0.2)');

  if (reducedMotion === 'reduce') {
    // Observe mutations even if the viewport has settled by the time an action returns.
    const viewportChanges = await viewport.evaluateHandle((element) => {
      const changes = [];
      const observer = new MutationObserver((records) => changes.push(...records));
      observer.observe(element, { attributes: true, attributeFilter: ['style'] });
      return changes;
    });
    await handler.dblclick();
    await page.mouse.move(1100, 100);
    await waitForStyle(edge, 'filter', 'saturate(0.2)');
    await label.hover();
    await waitForStyle(edge, 'filter', 'saturate(0.2)');
    await page.mouse.move(1100, 100);
    await page.keyboard.press('Escape');
    await waitForStyle(edge, 'filter', 'none');

    await region.locator('.react-flow').evaluate((flow) => flow.focus({ preventScroll: true }));
    await tabTo(page, handler);
    await page.keyboard.press('p');
    await page.keyboard.press('Tab');
    assert.ok(await nextHandler.evaluate((element) => element.matches(':focus-visible')));
    await waitForStyle(handler, 'filter', 'none');
    await label.hover();
    await waitForStyle(edge, 'filter', 'saturate(0.2)');
    await page.keyboard.press('Escape');
    await waitForStyle(edge, 'filter', 'none');
    await page.mouse.move(1100, 100);
    await waitForStyle(handler, 'filter', 'saturate(0.2)');
    await page.waitForTimeout(500);
    assert.equal(await viewportChanges.evaluate((changes) => changes.length), 0, 'focus changed the viewport with reduced motion');
    console.log('Reduced motion: pointer and keyboard pins persisted through input changes and Escape cleared them without viewport mutations.');
  } else {
    const dimmedNode = region.locator('.react-flow__node [data-likec4-dimmed]').first();
    await handler.dblclick();
    await dimmedNode.waitFor({ state: 'attached' });
    await page.keyboard.press('Escape');
    await dimmedNode.waitFor({ state: 'detached' });
    console.log('Normal motion: native node focus activated and Escape cleared it.');
  }

  console.log('LikeC4 browser checks passed: direct entry, delayed hover, click, keyboard selection, close/reopen, and highlight priority.');
} finally {
  await browser.close();
}
