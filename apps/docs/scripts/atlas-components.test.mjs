import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { registerHooks } from 'node:module';
import { test } from 'node:test';
import { JSDOM } from 'jsdom';
import { act, createElement as h } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ts from 'typescript';

const atlas = new URL('../components/atlas/', import.meta.url).href;
const storybook = {
  snapshot: { revision: 'a'.repeat(40), observed_revision: 'b'.repeat(40) },
  docs: [{ id: 'test--docs' }],
  stories: [{ id: 'test--default' }],
};
// Exercise the actual TSX components with the installed test runner.
const hooks = registerHooks({
  resolve(specifier, context, next) {
    if (context.parentURL?.startsWith(atlas) && specifier === '@/lib/component-snapshots') {
      return { url: `data:text/javascript,${encodeURIComponent(
        `export const getStorybookEntries = () => (${JSON.stringify(storybook)})`
      )}`, shortCircuit: true };
    }
    if (context.parentURL?.startsWith(atlas) && specifier.startsWith('./') && !/\.tsx?$/.test(specifier)) {
      const extension = specifier === './use-diagram-theme' ? '.ts' : '.tsx';
      return next(specifier + extension, context);
    }
    return next(specifier, context);
  },
  load(url, context, next) {
    if (!url.startsWith(atlas) || !/\.tsx?$/.test(url)) return next(url, context);
    const { outputText } = ts.transpileModule(readFileSync(new URL(url), 'utf8'), {
      compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ESNext },
      fileName: new URL(url).pathname,
    });
    return { format: 'module', source: outputText, shortCircuit: true };
  },
});
const [{ ContentTable }, { SourceRef }, { Mermaid }, { StoryList }, { TraceLayer }, { EvidenceStatus }] = await Promise.all([
  import('../components/atlas/content-table.tsx'),
  import('../components/atlas/source-ref.tsx'),
  import('../components/atlas/mermaid.tsx'),
  import('../components/atlas/story-list.tsx'),
  import('../components/atlas/trace-layer.tsx'),
  import('../components/atlas/evidence-status.tsx'),
]);
hooks.deregister();

test('StoryList and Storybook SourceRef display the observation and the separate batch', () => {
  const { revision, observed_revision: observed } = storybook.snapshot;
  const ref = h(SourceRef, { kind: 'storybook', storyId: 'test--default',
    rev: observed, batchRev: revision, status: 'verified' });
  const { window } = new JSDOM(renderToStaticMarkup(h('div', null, h(StoryList, { title: 'Test' }), ref)));
  try {
    const { document } = window;
    const list = document.querySelector('section');
    for (const link of list.querySelectorAll('a')) {
      assert.match(link.title, /검증 기준 b{40}$/);
    }
    assert.match(list.textContent, /배치 a{7}에서 재검증하지 않음/);
    assert.match(document.querySelector('div > .hub-source').textContent, /배치 a{7}에서 재검증하지 않음/);
  } finally {
    window.close();
  }
});

test('evidence table links cells to real column headers and adds visual mobile labels', () => {
  const evidence = h(SourceRef, { kind: 'git', repo: 'owner/repo', rev: 'a'.repeat(40), path: 'one/two/file.ts' });
  const table = (cell) => h(ContentTable, null,
    h('thead', null, h('tr', null, h('th', null, '경로'), h('th', null, h('em', null, '근거')))),
    h('tbody', null, h('tr', null, h('td', null, 'API'), h('td', null, cell))),
  );
  const { window } = new JSDOM(renderToStaticMarkup(h('div', null, table(evidence), table('plain'))));
  try {
    const [withSource, plain] = window.document.querySelectorAll('table');
    assert.equal(withSource.className, 'hub-source-table');
    assert.equal(withSource.rows[1].getAttribute('role'), 'row');
    for (const [index, cell] of [...withSource.rows[1].cells].entries()) {
      const header = window.document.getElementById(cell.getAttribute('headers'));
      const label = cell.querySelector('.hub-source-table-label');
      assert.equal(header, withSource.rows[0].cells[index]);
      assert.equal(header.getAttribute('scope'), 'col');
      assert.equal(label.textContent, header.textContent);
      assert.equal(label.getAttribute('aria-hidden'), 'true');
    }
    assert.equal(withSource.querySelector('.hub-source-label').textContent, 'one/two/file.ts');
    assert.equal(withSource.querySelectorAll('.hub-source-label wbr').length, 2);
    assert.equal(plain.querySelector('.hub-source-table-label'), null);
  } finally {
    window.close();
  }
});

test('trace table keeps layer and status badges intact and reserves room for them', () => {
  const table = h(ContentTable, null,
    h('thead', null, h('tr', null, h('th', null, '계층과 상태'), h('th', null, '근거'))),
    h('tbody', null, h('tr', null,
      h('td', null, h(TraceLayer, { layer: 'frontend' }), ' ', h(EvidenceStatus, { status: 'verified' })),
      h('td', null, h(SourceRef, { kind: 'git', repo: 'owner/repo', rev: 'a'.repeat(40), path: 'src/view.ts' })),
    )),
  );
  const css = readFileSync(new URL('../app/globals.css', import.meta.url), 'utf8');
  const { window } = new JSDOM(renderToStaticMarkup(table));
  try {
    const { document } = window;
    const style = document.createElement('style');
    style.textContent = css.replace(/^@import .*;$/gm, '');
    document.head.append(style);
    const [layerCell, sourceCell] = document.querySelectorAll('td');
    assert.equal(window.getComputedStyle(layerCell).minInlineSize, '128px');
    assert.equal(window.getComputedStyle(sourceCell).minInlineSize, 'auto');
    const chips = layerCell.querySelectorAll('.hub-chip');
    assert.equal(chips.length, 2);
    for (const chip of chips) assert.equal(window.getComputedStyle(chip).whiteSpace, 'nowrap');
  } finally {
    window.close();
  }
});

test('Mermaid fits the frame width without capping height or upscaling and opens at natural size', async (t) => {
  const { window } = new JSDOM('<main></main>', { pretendToBeVisual: true });
  let resizeOverview;
  const globals = {
    window, document: window.document, navigator: window.navigator,
    DOMParser: window.DOMParser, MutationObserver: window.MutationObserver,
    ResizeObserver: class {
      constructor(callback) { resizeOverview = callback; }
      observe() {}
      disconnect() {}
    },
  };
  for (const [name, value] of Object.entries({ ...globals, IS_REACT_ACT_ENVIRONMENT: true })) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, name);
    Object.defineProperty(globalThis, name, { configurable: true, value });
    t.after(() => {
      if (previous) Object.defineProperty(globalThis, name, previous);
      else delete globalThis[name];
    });
  }
  const { default: mermaid } = await import('mermaid');
  const svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-8 -8 1200 900" width="100%"></svg>';
  t.mock.method(mermaid, 'render', async () => ({ svg }));
  const { createRoot } = await import('react-dom/client');
  const { document } = window;
  const root = createRoot(document.querySelector('main'));

  try {
    await act(async () => root.render(h(Mermaid, { chart: 'sequenceDiagram\naccTitle: Finding 시퀀스\nA->>B: Example' })));
    const [inline, expanded] = document.querySelectorAll('[role=region]');
    for (const region of [inline, expanded]) {
      assert.equal(region.tabIndex, 0);
      assert.equal(region.getAttribute('aria-label'), 'Finding 시퀀스');
    }
    const opener = document.querySelector('button[aria-haspopup=dialog]');
    const dialog = document.getElementById(opener.getAttribute('aria-controls'));
    const [zoomOut, zoomIn, fit, close] = dialog.querySelectorAll('button');
    const image = expanded.querySelector('img');
    assert.deepEqual([zoomOut, zoomIn, fit, close].map((button) => button.textContent.trim()),
      ['축소', '확대', '화면에 맞춤', '닫기']);
    assert.equal(document.getElementById(dialog.getAttribute('aria-labelledby')).textContent, 'Finding 시퀀스');
    assert.equal(decodeURIComponent(image.getAttribute('src').split(',')[1]), svg);
    const css = readFileSync(new URL('../app/globals.css', import.meta.url), 'utf8');
    const art = inline.querySelector('svg').parentElement;
    assert.equal(art.style.inlineSize, '1200px');
    const artRules = css.match(/\.hub-mermaid-art\s*\{([^}]*)\}/)[1];
    const svgRules = css.match(/\.hub-mermaid-art > svg\s*\{([^}]*)\}/)[1];
    const frameRules = css.match(/\.hub-mermaid-overview\s*\{([^}]*)\}/)[1];
    assert.match(artRules, /(?:^|[;\s])max-inline-size: 100%;/);
    assert.match(svgRules, /(?:^|[;\s])inline-size: 100%;/);
    assert.match(svgRules, /(?:^|[;\s])block-size: auto;/);
    for (const rules of [artRules, svgRules, frameRules]) {
      assert.doesNotMatch(rules, /(?:^|[;\s])max-(?:block-size|height):/);
      assert.doesNotMatch(rules, /(?:^|[;\s])overflow(?:-[\w-]+)?:\s*(?:auto|scroll|hidden|clip)\b/);
    }
    await act(async () => resizeOverview([{ contentRect: { width: 720 } }]));
    assert.equal(document.querySelector('.hub-mermaid-note'), null);
    await act(async () => resizeOverview([{ contentRect: { width: 719 } }]));
    const note = document.getElementById(inline.getAttribute('aria-describedby'));
    assert.match(note.textContent, /축소된 도식.*크게 보기.*원래 크기/);
    await act(async () => resizeOverview([{ contentRect: { width: 800 } }]));
    assert.equal(inline.hasAttribute('aria-describedby'), false);
    assert.equal(document.querySelector('.hub-mermaid-note'), null);

    // Simulate modal and scroll behavior. jsdom does not perform browser layout.
    dialog.showModal = () => {
      dialog.open = true;
    };
    dialog.close = () => {
      dialog.open = false;
      dialog.dispatchEvent(new window.Event('close'));
    };
    Object.defineProperties(expanded, {
      clientWidth: { value: 600 },
      clientHeight: { value: 360 },
    });
    expanded.scrollTo = (x, y) => {
      expanded.scrollLeft = x;
      expanded.scrollTop = y;
    };

    expanded.scrollTo(50, 70);
    await act(async () => opener.click());
    assert.equal(dialog.open, true);
    assert.equal(document.activeElement, close);
    assert.deepEqual([expanded.scrollLeft, expanded.scrollTop], [0, 0]);
    assert.deepEqual([image.style.inlineSize, image.style.blockSize], ['1200px', '900px']);
    await act(async () => zoomIn.click());
    assert.deepEqual([image.style.inlineSize, image.style.blockSize], ['1500px', '1125px']);
    await act(async () => zoomOut.click());
    assert.deepEqual([image.style.inlineSize, image.style.blockSize], ['1200px', '900px']);
    expanded.scrollTo(25, 65);
    await act(async () => fit.click());
    assert.deepEqual([image.style.inlineSize, image.style.blockSize], ['480px', '360px']);
    assert.deepEqual([expanded.scrollLeft, expanded.scrollTop], [0, 0]);

    // Model the browser's default Escape action on an open modal.
    const cancel = new window.Event('cancel', { cancelable: true });
    if (dialog.dispatchEvent(cancel)) dialog.close();
    assert.equal(dialog.open, false);
    assert.equal(document.activeElement, opener);

    await act(async () => opener.click());
    assert.deepEqual([image.style.inlineSize, image.style.blockSize], ['1200px', '900px']);
    close.click();
    assert.equal(dialog.open, false);
    assert.equal(document.activeElement, opener);
  } finally {
    await act(async () => root.unmount());
    window.close();
  }
});
