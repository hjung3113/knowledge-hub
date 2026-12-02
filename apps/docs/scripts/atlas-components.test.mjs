import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { registerHooks } from 'node:module';
import { test } from 'node:test';
import { frontmatter } from 'fumadocs-core/content/md/frontmatter';
import { DocsPage } from 'fumadocs-ui/layouts/docs/page';
import { JSDOM } from 'jsdom';
import { act, createElement as h } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ts from 'typescript';
import { erOverview } from '../lib/er-overview.mjs';
import { fitDiagram } from '../lib/mermaid-sizing.mjs';

const content = new URL('../content/docs/', import.meta.url);
const findingErd = frontmatter(readFileSync(new URL('features/finding/erd.mdx', content), 'utf8')).content;
const findingErdChart = findingErd.match(/^```mermaid\n([\s\S]+?)\n```$/m)[1];

const atlas = new URL('../components/atlas/', import.meta.url).href;
const storybook = {
  snapshot: { revision: 'a'.repeat(40), observed_revision: 'b'.repeat(40) },
  docs: [{ id: 'test--docs' }],
  stories: [{ id: 'test--default' }],
};
// Exercise the actual TSX components with the installed test runner.
const hooks = registerHooks({
  resolve(specifier, context, next) {
    if (context.parentURL?.startsWith(atlas) && specifier.startsWith('@/lib/') && specifier.endsWith('.mjs')) {
      return next(new URL('../' + specifier.slice(2), import.meta.url).href, context);
    }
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
const [{ ContentTable }, { SourceRef }, { Mermaid }, { StoryList }, { TraceLayer }, { EvidenceStatus }, { Shot, Mark }] = await Promise.all([
  import('../components/atlas/content-table.tsx'),
  import('../components/atlas/source-ref.tsx'),
  import('../components/atlas/mermaid.tsx'),
  import('../components/atlas/story-list.tsx'),
  import('../components/atlas/trace-layer.tsx'),
  import('../components/atlas/evidence-status.tsx'),
  import('../components/atlas/handbook.tsx'),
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

test('glossary table wrapping and link layout stay inside the glossary', () => {
  const table = `<table><tr><th>용어</th><th>정의</th><th>피할 말</th><th>원문</th><th>허브 페이지</th></tr>
    <tr><td>Kernel&#10;<code>@ap/kernel</code></td><td>정의</td><td></td>
    <td><a href="/GLOSSARY.md#L1">#L1</a></td><td><a href="/docs/">개요</a></td></tr></table>`;
  const css = readFileSync(new URL('../app/globals.css', import.meta.url), 'utf8');
  const { window } = new JSDOM(`<div class="prose">${table}</div><div class="prose hub-glossary">${table}</div>`);
  try {
    const { document } = window;
    const style = document.createElement('style');
    style.textContent = css.replace(/^@import .*;$/gm, '');
    document.head.append(style);
    const [plain, glossary] = document.querySelectorAll('table');
    const cssOf = (scope, selector) => window.getComputedStyle(scope.querySelector(selector));
    assert.notEqual(window.getComputedStyle(plain).inlineSize, '100%');
    assert.notEqual(cssOf(plain, 'th').whiteSpace, 'nowrap');
    assert.notEqual(cssOf(plain, 'td').overflowWrap, 'anywhere');
    assert.notEqual(cssOf(plain, 'td:nth-child(4)').whiteSpace, 'nowrap');
    assert.equal(window.getComputedStyle(glossary).inlineSize, '100%');
    assert.equal(cssOf(glossary, 'th').whiteSpace, 'nowrap');
    assert.equal(cssOf(glossary, 'td').whiteSpace, 'pre-line');
    assert.equal(cssOf(glossary, 'td code').whiteSpace, 'nowrap');
    assert.equal(cssOf(glossary, 'td:nth-child(4)').whiteSpace, 'nowrap');
    assert.equal(cssOf(glossary, 'td:last-child a').display, 'block');
  } finally {
    window.close();
  }
});

test('Finding diagram frames use the full available page width', () => {
  const css = readFileSync(new URL('../app/globals.css', import.meta.url), 'utf8');
  const frameRules = css.match(/\.hub-mermaid-overview\s*\{([^}]*)\}/)[1];
  assert.doesNotMatch(frameRules, /(?:^|[;\s])(?:max-)?(?:inline-size|width):/);

  // jsdom does not compute viewport widths. Check the Fumadocs layout and
  // block-frame sizing that let the frame fill the main column in a browser.
  for (const file of ['features/finding/erd.mdx', 'features/finding/trace.mdx', 'features/finding/flow.mdx']) {
    const { data } = frontmatter(readFileSync(new URL(file, content), 'utf8'));
    const html = renderToStaticMarkup(h(DocsPage, {
      full: data.full,
      breadcrumb: { enabled: false },
      footer: { enabled: false },
      slots: { toc: { provider: ({ children }) => children, main: () => h('aside') } },
    }, h('div', { className: 'hub-mermaid-overview' })));
    const { window } = new JSDOM(html);
    try {
      const frame = window.document.querySelector('[data-layout-content][data-full="true"] .hub-mermaid-overview');
      assert.ok(frame, file);
      assert.ok(frame.closest('article').classList.contains('w-full'), file);
      assert.ok(frame.closest('article').classList.contains('max-w-[1168px]'), file);
      assert.equal(window.document.querySelector('aside'), null, file);
    } finally {
      window.close();
    }
  }
});

test('Finding ERD overview keeps table names and relationships without attribute rows', () => {
  const overview = erOverview(findingErdChart);
  assert.ok(overview);
  const entities = (chart) => chart.match(/^\s*\w+\["[^"]+"\]/gm);
  const relationships = (chart) => chart.match(/^\s*\w+ [|o{}.-]+ \w+(?= : )/gm);
  assert.deepEqual(entities(overview), entities(findingErdChart));
  assert.deepEqual(relationships(overview), relationships(findingErdChart));
  assert.match(findingErdChart, /\bworkspace_id FK\b/);
  assert.doesNotMatch(overview, /(?:\s\{$|\b(?:PK|FK)\b|workspace_id)/m);
});

test('Mermaid fits each axis and caps zoom at 2×', () => {
  const diagram = { width: 1200, height: 900 };
  assert.equal(fitDiagram(diagram, { width: 640, height: 480 }), 8 / 15);
  assert.equal(fitDiagram(diagram, { width: 600, height: 700 }), 0.5);
  assert.equal(fitDiagram(diagram, { width: 600, height: 360 }), 0.4);
  assert.equal(fitDiagram(diagram, { width: 1500, height: 1200 }), 1.25);
  assert.equal(fitDiagram(diagram, { width: 3000, height: 2500 }), 2);
  assert.equal(fitDiagram(diagram, { width: 0, height: 0 }), 1);
});

test('Mermaid fits the frame width without capping height and opens fitted to the dialog', async (t) => {
  const { window } = new JSDOM('<main></main>', { pretendToBeVisual: true });
  let resizeOverview;
  const globals = {
    window, document: window.document, navigator: window.navigator,
    DOMParser: window.DOMParser, XMLSerializer: window.XMLSerializer, MutationObserver: window.MutationObserver,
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
  const route = btoa(JSON.stringify([{ x: 0, y: 0 }, { x: 20, y: 20 }, { x: 40, y: 10 }]));
  const curvedPath = 'M0,0C10,5,30,10,40,10';
  const fallbackRoutes = [
    '%', '', btoa('{'), btoa('{}'), btoa('[]'), btoa('[{"x":0,"y":0}]'),
    btoa('[{"x":0,"y":0},null]'), btoa('[{"x":0,"y":0},{"x":40}]'),
    btoa('[{"x":0,"y":0},{"x":1e309,"y":10}]'),
    btoa('[{"x":0,"y":0},{"x":40,"y":"10"}]'),
    btoa('[{"x":0,"y":1},{"x":40,"y":10}]'),
    btoa('[{"x":0,"y":0},{"x":40,"y":11}]'),
  ];
  const erFixture = readFileSync(new URL('fixtures/mermaid-er-relationships.svg', import.meta.url), 'utf8');
  const detailSvg = svg.replace('1200 900', '3400 1800').replace('</svg>',
    fallbackRoutes.map((data) => `<path class="relationshipLine" data-fallback="" data-points="${data}" d="${curvedPath}"
      marker-start="url(#start)" marker-end="url(#end)"></path>`).join('') +
    `<path class="relationshipLine" data-points="${route}" d="${curvedPath}"></path>` +
    erFixture +
    '<foreignObject><div xmlns="http://www.w3.org/1999/xhtml">workspace_id,<br>request_id</div></foreignObject></svg>');
  const initialize = t.mock.method(mermaid, 'initialize');
  const render = t.mock.method(mermaid, 'render', async (_id, chart) => ({
    svg: chart.includes('uuid workspace_id FK') ? detailSvg : svg,
  }));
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
    // Accent paint reaches shapes Mermaid nests one group deeper (double circle, multi-line state title).
    const themeCss = initialize.mock.calls.at(-1).arguments[0].themeCSS;
    const paintSelectors = (property) => themeCss.match(new RegExp(`([^}]+)\\{\\s*${property}: var\\(--atlas-node-${property}\\)`))[1].trim();
    const shapes = new JSDOM(`<svg xmlns="http://www.w3.org/2000/svg">
      <g class="node atlas-accent"><g class="label-container"><circle id="outer"></circle><circle id="inner"></circle></g></g>
      <g class="node atlas-accent"><g><rect id="title" class="title-state"></rect></g></g>
      <g class="node"><g class="label-container"><circle id="plain"></circle></g></g></svg>`).window.document;
    for (const property of ['fill', 'stroke']) {
      const painted = [...shapes.querySelectorAll(paintSelectors(property))].map((shape) => shape.id);
      assert.deepEqual(painted.filter((id) => ['outer', 'inner', 'title', 'plain'].includes(id)).sort(), ['inner', 'outer', 'title']);
    }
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
    expanded.getBoundingClientRect = () => new window.DOMRect(0, 0, 600, 360);
    expanded.scrollTo = (x, y) => {
      expanded.scrollLeft = x;
      expanded.scrollTop = y;
    };

    expanded.scrollTo(50, 70);
    await act(async () => opener.click());
    assert.equal(dialog.open, true);
    assert.equal(document.activeElement, close);
    assert.deepEqual([expanded.scrollLeft, expanded.scrollTop], [0, 0]);
    assert.deepEqual([image.style.inlineSize, image.style.blockSize], ['480px', '360px']);
    await act(async () => zoomIn.click());
    assert.deepEqual([image.style.inlineSize, image.style.blockSize], ['600px', '450px']);
    await act(async () => zoomOut.click());
    assert.deepEqual([image.style.inlineSize, image.style.blockSize], ['480px', '360px']);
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
    assert.deepEqual([image.style.inlineSize, image.style.blockSize], ['480px', '360px']);
    close.click();
    assert.equal(dialog.open, false);
    assert.equal(document.activeElement, opener);

    await act(async () => root.render(h(Mermaid, { chart: findingErdChart })));
    const [, overviewCall, detailCall] = render.mock.calls;
    assert.match(overviewCall.arguments[1], /direction LR/);
    assert.doesNotMatch(overviewCall.arguments[1], /uuid workspace_id FK/);
    assert.match(detailCall.arguments[1], /uuid workspace_id FK/);
    assert.equal(art.style.inlineSize, '1200px');
    const expandedSvg = decodeURIComponent(image.getAttribute('src').split(',')[1]);
    const expandedXml = new window.DOMParser().parseFromString(expandedSvg, 'image/svg+xml');
    assert.equal(expandedXml.querySelector('parsererror'), null);
    const fallbackPaths = [...expandedXml.querySelectorAll('[data-fallback]')];
    assert.equal(fallbackPaths.length, fallbackRoutes.length);
    for (const path of fallbackPaths) {
      assert.equal(path.getAttribute('d'), curvedPath);
      assert.equal(path.getAttribute('marker-start'), 'url(#start)');
      assert.equal(path.getAttribute('marker-end'), 'url(#end)');
    }
    assert.equal(expandedXml.querySelector(`[data-points="${route}"]`).getAttribute('d'), 'M0,0L20,20L40,10');
    const fixtureXml = new window.DOMParser().parseFromString(erFixture, 'image/svg+xml');
    const original = fixtureXml.querySelector('path.relationshipLine');
    const straightened = expandedXml.getElementById(original.id);
    assert.match(original.getAttribute('d'), /[CQ]/);
    assert.doesNotMatch(straightened.getAttribute('d'), /[CQ]/);
    assert.equal(straightened.getAttribute('d').split('L')[0], original.getAttribute('d').split('L')[0]);
    assert.equal(straightened.getAttribute('d').split('L').at(-1), original.getAttribute('d').split('L').at(-1));
    for (const name of ['marker-start', 'marker-end']) {
      assert.match(original.getAttribute(name), /^url\(#/);
      assert.equal(straightened.getAttribute(name), original.getAttribute(name));
    }
    assert.equal(expandedXml.querySelector('br').previousSibling.textContent, 'workspace_id,');
    expanded.getBoundingClientRect = () => new window.DOMRect(0, 0, 5100, 3600);
    await act(async () => opener.click());
    assert.deepEqual([image.style.inlineSize, image.style.blockSize], ['5100px', '2700px']);
    expanded.getBoundingClientRect = () => new window.DOMRect(0, 0, 9000, 5000);
    await act(async () => fit.click());
    assert.deepEqual([image.style.inlineSize, image.style.blockSize], ['6800px', '3600px']);
  } finally {
    await act(async () => root.unmount());
    window.close();
  }
});

test('handbook Shot keeps the raw capture and draws marks in its pixel space', () => {
  const html = renderToStaticMarkup(h(Shot, {
    src: '/learn/part1/home.jpg', alt: '홈 화면', label: '그림 2-1', width: '1440', height: '900',
    marks: 'box hl 306 446 1104 142; pin 3 1380 455',
  }, '플랫폼 홈'));
  const { document } = new JSDOM(html).window;
  assert.equal(document.querySelector('img').getAttribute('src'), '/learn/part1/home.jpg');
  assert.equal(document.querySelector('svg').getAttribute('viewBox'), '0 0 1440 900');
  assert.equal(document.querySelector('svg').getAttribute('aria-hidden'), 'true');
  const box = document.querySelector('rect');
  assert.deepEqual(['data-tone', 'x', 'y', 'width', 'height'].map((name) => box.getAttribute(name)),
    ['hl', '306', '446', '1104', '142']);
  assert.equal(document.querySelector('.hub-shot-pin text').textContent, '3');
  assert.equal(document.querySelector('.hub-shot-pin circle').getAttribute('cx'), '1380');
  assert.equal(document.querySelector('figcaption').textContent, '그림 2-1 플랫폼 홈');
  const plain = new JSDOM(renderToStaticMarkup(h(Shot, {
    src: '/learn/a.jpg', alt: '화면', label: '그림 1', width: '10', height: '10',
  }))).window.document;
  assert.equal(plain.querySelector('svg'), null);
});

test('handbook Mark names its meaning for screen readers', () => {
  const html = renderToStaticMarkup(h(Mark, { kind: 'new' }));
  assert.match(html, /role="img"/);
  assert.match(html, /aria-label="다른 플랫폼 문서에서 찾지 못한 기능"/);
});
