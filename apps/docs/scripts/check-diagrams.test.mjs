import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { checkLikeC4, checkMermaid } from './check-diagrams.mjs';

test('Mermaid reports the fence location and skips code examples in other languages', async (t) => {
  const root = mkdtempSync(path.join(os.tmpdir(), 'mermaid-gate-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  writeFileSync(path.join(root, 'example.mdx'), [
    '---', 'title: Test', '---', '', '````md', '```mermaid', 'wrong', '```', '````', '',
    '```mermaid', 'sequenceDiagram', '  A->>B: Test', '```', '',
    '```mermaid', 'sequenceDiagram', '  wrong', '```',
  ].join('\n'));
  const issues = await checkMermaid(root);
  assert.equal(issues.length, 1);
  assert.match(issues[0], /^example\.mdx:16:1:/);
});

test('LikeC4 reports an invalid model and its source file', (t) => {
  const root = mkdtempSync(path.join(os.tmpdir(), 'likec4-gate-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  mkdirSync(path.join(root, 'broken'));
  writeFileSync(path.join(root, 'broken', 'broken.c4'), 'specification { element }');
  const issues = checkLikeC4(root);
  assert.equal(issues.length, 1);
  assert.match(issues[0], /broken\.c4/);
});

test('Finding split keeps the component view coverage and the API handoff', (t) => {
  const root = mkdtempSync(path.join(os.tmpdir(), 'finding-views-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const model = fileURLToPath(new URL('../../../atlas/models/platform', import.meta.url));
  const cli = fileURLToPath(new URL('../node_modules/.bin/likec4', import.meta.url));
  const outfile = path.join(root, 'platform.json');
  const result = spawnSync(cli, ['export', 'json', '--skip-layout', model, '-o', outfile], { encoding: 'utf8' });
  assert.equal(result.status, 0, result.error?.message ?? result.stderr);
  const { views } = JSON.parse(readFileSync(outfile, 'utf8'));
  assert.deepEqual(Object.keys(views).sort(), ['finding_api_database', 'finding_frontend', 'index', 'platform_containers', 'platform_context']);

  const frontend = views.finding_frontend;
  const backend = views.finding_api_database;
  const nodeIds = (view) => view.nodes.map(({ id }) => id);
  const relationIds = (view) => view.edges.flatMap(({ relations }) => relations);
  assert.equal(new Set([...nodeIds(frontend), ...nodeIds(backend)]).size, 54);
  assert.equal(new Set([...relationIds(frontend), ...relationIds(backend)]).size, 63);
  for (const operation of ['list_operation', 'detail_operation', 'patch_operation']) {
    const id = `platform.platform_api.${operation}`;
    assert.ok(frontend.edges.some(({ source, target }) => source.startsWith('platform.platform_web.') && target === id), id);
    assert.ok(backend.edges.some(({ source, target }) => source.endsWith('_handler') && target === id), id);
  }
});
