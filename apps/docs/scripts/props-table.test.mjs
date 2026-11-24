import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { registerHooks } from 'node:module';
import { test } from 'node:test';
import { createElement as h } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ts from 'typescript';

const atlas = new URL('../components/atlas/', import.meta.url).href;
// Render the actual TSX component against the committed component snapshot.
const hooks = registerHooks({
  resolve(specifier, context, next) {
    if (!context.parentURL?.startsWith(atlas)) return next(specifier, context);
    if (specifier === '@/lib/component-snapshots') {
      return { url: new URL('../lib/component-snapshots.ts', import.meta.url).href, shortCircuit: true };
    }
    if (specifier.startsWith('./') && !/\.tsx?$/.test(specifier)) return next(`${specifier}.tsx`, context);
    return next(specifier, context);
  },
  load(url, context, next) {
    if (!url.startsWith(atlas) || !url.endsWith('.tsx')) return next(url, context);
    const { outputText } = ts.transpileModule(readFileSync(new URL(url), 'utf8'), {
      compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ESNext },
      fileName: new URL(url).pathname,
    });
    return { format: 'module', source: outputText, shortCircuit: true };
  },
});
const { PropsTable } = await import('../components/atlas/props-table.tsx');
hooks.deregister();

const attribute = (tag, name) => tag.match(new RegExp(`\\s${name}="([^"]*)"`))?.[1];

test('props table keeps each cell tied to its column header in the stacked layout', () => {
  const html = renderToStaticMarkup(h(PropsTable, { component: 'DetailDrawer' }));
  const table = html.match(/<table[^>]*>[\s\S]*<\/table>/)[0];
  const headers = [...table.matchAll(/<th\b[^>]*>([^<]*)<\/th>/g)];
  assert.deepEqual(headers.map(([, text]) => text), ['이름', '필수', '타입', '기본값', '설명']);
  const ids = headers.map(([tag]) => attribute(tag, 'id'));
  assert.equal(new Set(ids.filter(Boolean)).size, 5, 'every column header needs its own id');
  for (const [tag] of headers) assert.equal(attribute(tag, 'role'), 'columnheader');

  // The stacked layout changes `display`, which drops implicit table semantics: roles must be explicit.
  assert.equal(attribute(table.match(/<table[^>]*>/)[0], 'role'), 'table');
  assert.equal(attribute(table.match(/<thead[^>]*>/)[0], 'role'), 'rowgroup');
  assert.equal(attribute(table.match(/<tbody[^>]*>/)[0], 'role'), 'rowgroup');
  const rows = [...table.matchAll(/<tr\b[^>]*>[\s\S]*?<\/tr>/g)].map(([row]) => row);
  assert.ok(rows.length > 1);
  for (const row of rows) assert.equal(attribute(row.match(/<tr[^>]*>/)[0], 'role'), 'row');

  for (const row of rows.slice(1)) {
    const cells = [...row.matchAll(/<td\b[^>]*>(<span[^>]*>[^<]*<\/span>)?/g)];
    assert.equal(cells.length, 5);
    cells.forEach(([tag, label], index) => {
      assert.equal(attribute(tag, 'role'), 'cell');
      assert.equal(attribute(tag, 'headers'), ids[index]);
      // The visible card label repeats the header text, so assistive technology must not read it again.
      assert.equal(attribute(tag, 'data-label'), undefined);
      assert.equal(label, `<span class="hub-props-label" aria-hidden="true">${headers[index][1]}</span>`);
    });
  }
});

test('stacked props table hides its header row visually without removing it', () => {
  const css = readFileSync(new URL('../app/globals.css', import.meta.url), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
  const rule = (selector) => [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter(([, selectors]) => selectors.split(',').some((item) => item.trim() === selector))
    .map(([, , body]) => body);
  const head = rule('.hub-props-table thead');
  assert.equal(head.length, 1);
  assert.doesNotMatch(head[0], /display:\s*none|visibility:\s*hidden/);
  assert.match(head[0], /clip-path:\s*inset\(50%\)/);
  // Generated content from an attribute would be announced next to the linked header.
  assert.doesNotMatch(css, /\.hub-props-table[^{}]*::before/);
  assert.deepEqual(rule('.hub-props-label').map((body) => body.match(/display:\s*(\w+)/)[1]), ['none', 'block']);
});
