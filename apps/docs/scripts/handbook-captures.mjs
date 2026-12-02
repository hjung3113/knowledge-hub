// Retakes the learning handbook captures (docs/handbook.md §7) from a running platform on mock data.
// Run the platform first (`pnpm dev` in hjung3113/analytics-platform), then from apps/docs:
//   PLATFORM_ORIGIN=http://127.0.0.1:5173 node scripts/handbook-captures.mjs [name ...]
// Captures stay raw; numbered marks live in the page's <Shot marks="…">, so a retake keeps them.
import { mkdirSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const origin = process.env.PLATFORM_ORIGIN ?? 'http://127.0.0.1:5173';
const out = fileURLToPath(new URL('../public/learn/', import.meta.url));
const viewport = { width: 1440, height: 900 };
// The MEM Scope, the PHOTO process and two days, as a shared HW Time address carries them.
const HW_TIME = '/mars/hw-time?v=1&scopeId=MEM&roomNames=PHOTO&from=2026-09-24T00:00:00&to=2026-09-26T00:00:00';

async function settle(page) {
  await page.waitForLoadState('networkidle');
  // Drop the focus ring a finished click leaves, so captures show the resting screen.
  await page.evaluate(() => (document.activeElement instanceof HTMLElement) && document.activeElement.blur());
  await page.waitForTimeout(800);
}

const captures = {
  // Chapter 2: platform home.
  'ch2/home': async (page) => {
    await page.goto(new URL('/', origin).href);
  },
  // Chapter 2: HW Time, the one menu ported from the existing MARS, at its first step.
  'ch2/hw-time': async (page) => {
    await page.goto(new URL(HW_TIME, origin).href);
  },
  // Chapter 2: HW Time one step down, at the LK Module type.
  'ch2/hw-time-lk': async (page) => {
    await page.goto(new URL(HW_TIME, origin).href);
    await settle(page);
    await page.getByRole('button', { name: 'LK 단계로 이동', exact: true }).click();
  },
  // Chapter 2: the top of the VOC panel opened from the LK step.
  'ch2/voc-panel': {
    after: 'ch2/hw-time-lk',
    clip: { x: 1000, y: 0, width: 440, height: 270 },
    run: async (page) => {
      await settle(page);
      await page.getByRole('button', { name: 'VOC 등록', exact: true }).click();
    },
  },
  // Chapter 2: the top of the operations console change audit.
  'ch2/change-audit': {
    clip: { x: 292, y: 0, width: 1148, height: 420 },
    run: async (page) => {
      await page.goto(new URL('/operations/admin-audit', origin).href);
    },
  },
  // Chapter 4: HW Time before a Scope is chosen.
  'ch4/hw-time-no-scope': async (page) => {
    await page.goto(new URL('/mars/hw-time', origin).href);
  },
  // Chapter 4: HW Time with the raw table open and one row's detail drawer.
  'ch4/hw-time-drawer': async (page) => {
    await page.goto(new URL(`${HW_TIME}&pins=table`, origin).href);
    await settle(page);
    await page.getByRole('tab', { name: '원본 표' }).click();
    await settle(page);
    await page.getByRole('button', { name: 'PHOTO0120 보기', exact: true }).click();
  },
};

function spec(name) {
  const entry = captures[name];
  return typeof entry === 'function' ? { run: entry } : entry;
}

const names = process.argv.slice(2);
const unknown = names.filter((name) => !(name in captures));
if (unknown.length) throw new Error(`unknown capture: ${unknown.join(', ')}`);

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
try {
  for (const name of names.length ? names : Object.keys(captures)) {
    const context = await browser.newContext({ viewport, deviceScaleFactor: 1, locale: 'ko-KR', reducedMotion: 'reduce' });
    // The platform admin demo role sees every space, including the operations console (the e2e signInAs key).
    await context.addInitScript(() => localStorage.setItem('platform:role', JSON.stringify('admin')));
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    const { after, clip, run } = spec(name);
    if (after) await spec(after).run(page);
    await run(page);
    await settle(page);
    const file = path.join(out, `${name}.jpg`);
    mkdirSync(path.dirname(file), { recursive: true });
    await page.screenshot({ path: file, type: 'jpeg', quality: 82, clip });
    console.log(`captured ${name}`);
    await context.close();
  }
} finally {
  await browser.close();
}
