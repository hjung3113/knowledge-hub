import assert from 'node:assert/strict';
import { mkdtemp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import { runInNewContext } from 'node:vm';
import path from 'node:path';
import { test } from 'node:test';
import { JSDOM } from 'jsdom';
import { redirects, writeRedirects } from './write-redirects.mjs';

// The routes moved from origin/main at 0c499499. Keep this independent of the redirect configuration.
const moved = [
  ['', 'getting-started/'],
  ['system-atlas/', 'getting-started/#시스템-아틀라스'],
  ['system-atlas/architecture/', 'getting-started/#시스템-구조'],
  ['system-atlas/platform/', 'getting-started/map/'],
  ['data-apis/', 'server-data/'],
  ['data-apis/finding-erd/', 'features/finding/erd/'],
  ['flows/', 'features/#흐름과-uml'],
  ['flows/finding-status-change/', 'features/finding/flow/'],
  ['features/finding/', 'features/finding/trace/'],
  ['design-system/', 'platform-foundation/design-system/'],
  ['design-system/component-docs/', 'platform-foundation/design-system/component-docs/'],
  ['design-system/components/', 'platform-foundation/design-system/components/'],
  ['design-system/components/callout/', 'platform-foundation/design-system/components/callout/'],
  ['design-system/components/detail-drawer/', 'platform-foundation/design-system/components/detail-drawer/'],
  ['design-system/components/detail-panel-section-nav/', 'platform-foundation/design-system/components/detail-panel-section-nav/'],
  ['design-system/components/object-row/', 'platform-foundation/design-system/components/object-row/'],
  ['design-system/components/permission-blocked-panel/', 'platform-foundation/design-system/components/permission-blocked-panel/'],
  ['design-system/tokens/', 'platform-foundation/design-system/tokens/'],
  ['design-system/visual-guidelines/', 'platform-foundation/design-system/visual-guidelines/'],
  ['developer-guide/', 'guides/'],
  ['developer-guide/getting-started/', 'guides/getting-started/'],
  ['projects/', 'decisions-operations/projects/'],
];

async function writeFixturePages(out) {
  const headings = new Map();
  for (const [, target] of moved) {
    const [route, anchor] = target.split('#');
    const dir = path.join(out, 'docs', route);
    const html = (headings.get(dir) ?? '') + (anchor ? `<h2 id="${anchor}"></h2>` : '');
    headings.set(dir, html);
  }
  for (const [dir, html] of headings) {
    await mkdir(dir, { recursive: true });
    await writeFile(path.join(dir, 'index.html'), html);
  }
}

test('all moved main routes resolve to the new static page or section', async (t) => {
  const out = await mkdtemp(path.join(os.tmpdir(), 'hub-redirects-'));
  t.after(() => rm(out, { recursive: true, force: true }));
  assert.equal(Object.keys(redirects).length, moved.length);
  await writeFixturePages(out);

  await writeRedirects(out);
  await writeRedirects(out);
  for (const [oldRoute, target] of moved) {
    const old = '/docs/' + oldRoute;
    const newUrl = encodeURI('/docs/' + target);
    const html = await readFile(path.join(out, old, 'index.html'), 'utf8');
    const { window } = new JSDOM(html, { url: 'https://hub.example' + old });
    try {
      const { document } = window;
      assert.equal(document.querySelector('meta[http-equiv="refresh"]')?.content, `0; url=${newUrl}`, old);
      assert.equal(document.querySelector('link[rel="canonical"]')?.getAttribute('href'), newUrl, old);
      assert.equal(document.querySelector('a')?.getAttribute('href'), newUrl, old);
    } finally {
      window.close();
    }
  }
});

test('legacy bookmarks follow moved headings and the split Finding section', async (t) => {
  const out = await mkdtemp(path.join(os.tmpdir(), 'hub-bookmarks-'));
  t.after(() => rm(out, { recursive: true, force: true }));
  await writeFixturePages(out);
  await writeRedirects(out);

  for (const [old, anchor, target] of [
    ['design-system/tokens/', '추적-계층', 'platform-foundation/design-system/tokens/'],
    ['system-atlas/platform/', 'finding-컴포넌트', 'features/finding/components/'],
    ['system-atlas/platform/', '화면에서-api까지', 'features/finding/components/'],
    ['system-atlas/platform/', 'api에서-데이터베이스까지', 'features/finding/components/'],
    ['system-atlas/architecture/', '핵심-시스템', 'getting-started/'],
  ]) {
    const html = await readFile(path.join(out, 'docs', old, 'index.html'), 'utf8');
    const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
    const base = 'https://hub.example/docs/';
    const hash = encodeURI('#' + anchor);
    let navigated = '';
    runInNewContext(script, {
      URL,
      location: { href: base + old + hash, hash, replace: (url) => { navigated = url; } },
    });
    assert.equal(navigated, base + target + hash);
  }
});
