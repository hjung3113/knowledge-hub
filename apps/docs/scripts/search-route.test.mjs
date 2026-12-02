import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { registerHooks } from 'node:module';
import test from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { FrameworkProvider } from 'fumadocs-core/framework';
import { staticClient } from 'fumadocs-core/search/client/orama-static';
import { JSDOM } from 'jsdom';
import { fromMarkdown } from 'mdast-util-from-markdown';
import { act, createElement } from 'react';
import ts from 'typescript';
import { staticSearchOptions } from '../lib/static-search.ts';

const title = '메뉴접근권한을 <strong>Title</strong>';
const description = 'Description <em>literal</em> &amp; [label](example)';
const prose = 'Line &#8594; next &#45; Caf&eacute;';
const number = 'Literal number 8594';
const code = 'Code `` `&#8594;` ``';
// Fumadocs serializes a table row as a GFM table of the header and the row; backticks in two cells never pair.
const tableRow = '| 앞 | 가운데 | 뒤 |\n| --- | --- | --- |\n| a` | Move &#8594; | b` |';
const page = {
  path: 'fixture.mdx',
  url: '/docs/fixture/',
  data: { title, description },
};
const structuredData = {
  headings: [],
  contents: [prose, number, code, tableRow].map((content) => ({ content })),
};

const dialogUrl = new URL('../components/docs-search-dialog.tsx', import.meta.url).href;
const hooks = registerHooks({
  resolve(specifier, context, next) {
    if (specifier === '@/lib/source') {
      const fixture = `export const source = {
        getPages: () => [${JSON.stringify(page)}].map((page) => ({
          ...page, data: { ...page.data, structuredData: async () => (${JSON.stringify(structuredData)}) }
        })),
        getPageTree: () => ({ children: [] }),
      };`;
      return { url: `data:text/javascript,${encodeURIComponent(fixture)}`, shortCircuit: true };
    }
    if (specifier === '@/lib/static-search') {
      return next(new URL('../lib/static-search.ts', import.meta.url).href, context);
    }
    return next(specifier, context);
  },
  load(url, context, next) {
    if (url !== dialogUrl) return next(url, context);
    const { outputText } = ts.transpileModule(readFileSync(new URL(url), 'utf8'), {
      compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ESNext },
      fileName: new URL(url).pathname,
    });
    return { format: 'module', source: outputText, shortCircuit: true };
  },
});
const { GET } = await import('../app/api/search/route.ts');

const json = await (await GET()).text();
const client = staticClient({
  ...staticSearchOptions, from: `data:application/json;base64,${Buffer.from(json).toString('base64')}`,
});

test('the exported title and description parse as literal text', async () => {
  for (const [query, expected] of [['메뉴접근권한', title], ['Description', description]]) {
    const results = await client.search(query);
    assert.ok(results.some(({ content }) => {
      const children = fromMarkdown(content).children[0]?.children;
      return children?.length === 1 && children[0].type === 'text' && children[0].value === expected;
    }), `No literal result for ${query}`);
  }
});

test('the index decodes prose character references and preserves literal code', async () => {
  const texts = async (query) => (await client.search(query))
    .filter(({ type }) => type === 'text').map(({ content }) => content);
  assert.deepEqual((await texts('8594')).sort(), [code, number].sort());
  assert.deepEqual(await texts('45'), []);
  assert.deepEqual(await texts('café'), [prose]);
  assert.deepEqual(await texts('eacute'), []);
  assert.deepEqual(await texts('Move'), [tableRow]);
});

async function renderedResult(read) {
  const deadline = Date.now() + 2_000;
  let result = read();
  while (!result && Date.now() < deadline) {
    await act(async () => { await delay(10); });
    result = read();
  }
  assert.ok(result, 'Expected the search dialog to update');
  return result;
}

test('the dialog retries a failed index response and finds the current query', async (t) => {
  const { window } = new JSDOM('<main></main>', { pretendToBeVisual: true, url: 'https://hub.example/' });
  t.after(() => window.close());
  const globals = {
    window, document: window.document, navigator: window.navigator,
    IS_REACT_ACT_ENVIRONMENT: true,
    ResizeObserver: class { observe() {} disconnect() {} },
  };
  for (const key of ['Element', 'HTMLElement', 'HTMLUnknownElement', 'HTMLTableElement', 'Node', 'ShadowRoot',
    'MutationObserver', 'getComputedStyle', 'innerWidth', 'innerHeight',
    'requestAnimationFrame', 'cancelAnimationFrame']) {
    globals[key] = window[key];
  }
  for (const [key, value] of Object.entries(globals)) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, key);
    Object.defineProperty(globalThis, key, { configurable: true, value });
    t.after(() => {
      if (previous) Object.defineProperty(globalThis, key, previous);
      else delete globalThis[key];
    });
  }
  const requests = [];
  t.mock.method(globalThis, 'fetch', async (url) => {
    requests.push(url);
    return requests.length === 1 ? new Response(null, { status: 503 }) : new Response(json);
  });
  const [{ createRoot }, { DocsSearchDialog }] = await Promise.all([
    import('react-dom/client'), import(dialogUrl),
  ]);
  hooks.deregister();
  const root = createRoot(window.document.querySelector('main'));
  try {
    await act(async () => root.render(createElement(FrameworkProvider, { useRouter: () => ({}) },
      createElement(DocsSearchDialog, { open: true, onOpenChange() {} }))));
    const input = await renderedResult(() => window.document.querySelector('input'));
    await act(async () => {
      Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set.call(input, '메뉴접근권한');
      input.dispatchEvent(new window.Event('input', { bubbles: true }));
    });
    await renderedResult(() => [...window.document.querySelectorAll('[role="status"]')]
      .find((status) => /Search failed/.test(status.textContent)));
    const retry = [...window.document.querySelectorAll('button')].find((button) => button.textContent === '다시 시도');
    assert.ok(retry, 'Expected a retry control after the failed response');
    await act(async () => retry.click());
    const list = await renderedResult(() => window.document.querySelector('[role="listbox"]'));
    assert.ok(list.textContent.includes(title));
    assert.equal(input.value, '메뉴접근권한');
    assert.equal(window.document.activeElement, input);
    assert.deepEqual(requests, ['/api/search', '/api/search?retry=1']);
  } finally {
    await act(async () => root.unmount());
  }
});
