import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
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
