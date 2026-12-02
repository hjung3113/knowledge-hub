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

// Choose the MEM Scope the way a first-time user does; later pages reuse it through the analysis Context.
async function chooseMemScope(page) {
  const recent = page.getByRole('button', { name: /최근 Scope 적용/ }).first();
  if (await recent.isVisible().catch(() => false)) {
    await recent.click();
    return;
  }
  await page.getByRole('button', { name: /^Scope:/ }).first().click();
  await page.getByRole('menuitemradio', { name: /^MEM/ }).first().click();
}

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
  // Chapter 2: MARS productivity overview with the MEM Scope.
  'ch2/productivity-overview': async (page) => {
    await page.goto(new URL('/mars/productivity-overview', origin).href);
    await chooseMemScope(page);
  },
  // Chapter 2: cycle time detail reached from the overview, one equipment chosen.
  'ch2/cycle-time': async (page) => {
    await page.goto(new URL('/mars/productivity-overview', origin).href);
    await chooseMemScope(page);
    await settle(page);
    await page.getByRole('link', { name: /사이클타임 상세 보기/ }).or(page.getByRole('button', { name: /사이클타임 상세 보기/ })).first().click();
    await settle(page);
    await page.getByText('공정을 선택하세요').first().click();
    const target = page.getByRole('dialog', { name: '대상' });
    await target.getByRole('button', { name: 'PHOTO만 선택' }).click();
    await target.getByRole('checkbox', { name: 'PHOTO0106 선택' }).click();
    await page.getByRole('button', { name: /^(조건|고정 .*) 적용/ }).click();
    await page.getByRole('button', { name: '적용', exact: true }).click();
  },
  // Chapter 2: the top of the VOC panel opened from the cycle time detail.
  'ch2/voc-panel': {
    after: 'ch2/cycle-time',
    clip: { x: 1000, y: 0, width: 440, height: 270 },
    run: async (page) => {
      await page.getByRole('button', { name: 'VOC 등록' }).first().click();
    },
  },
  // Chapter 2: the top of the operations console change audit.
  'ch2/change-audit': {
    clip: { x: 292, y: 0, width: 1148, height: 420 },
    run: async (page) => {
      await page.goto(new URL('/operations/admin-audit', origin).href);
    },
  },
  // Chapter 4: equipment master before a Scope is chosen.
  'ch4/equipment-no-scope': async (page) => {
    await page.goto(new URL('/equipment', origin).href);
  },
  // Chapter 4: equipment master with one row's detail drawer open.
  'ch4/equipment-drawer': async (page) => {
    await page.goto(new URL('/equipment', origin).href);
    await chooseMemScope(page);
    await settle(page);
    await page.getByRole('button', { name: 'PHOTO0106 보기', exact: true }).click();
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
