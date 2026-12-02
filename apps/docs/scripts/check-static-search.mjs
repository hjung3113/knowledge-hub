import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { mock } from 'node:test';
import { staticClient } from 'fumadocs-core/search/client/orama-static';
import { staticSearchOptions } from '../lib/static-search.ts';

const index = await readFile(new URL(`../out${staticSearchOptions.from}`, import.meta.url));
// The in-house host has no per-file limit (ADR-0003 D4); print the size so growth shows in build logs (#135).
console.log(`index: ${index.byteLength} bytes`);
assert.ok(!/<SourceRef\b[^>]*\b(?:repo|path|rev)=/.test(index.toString()),
  'The exported index included raw SourceRef attributes');
mock.method(globalThis, 'fetch', async (url) => {
  assert.equal(url, staticSearchOptions.from);
  return new Response(index);
});
const client = staticClient(staticSearchOptions);

for (const query of ['권한', 'Scope', '설비', '조회 선언', 'Finding', '상세 패널']) {
  const results = await client.search(query);
  const match = results.find((result) => result.content.toLowerCase().includes(query.toLowerCase()));
  assert.ok(match, `The exported index returned no matching text for ${query}`);
  console.log(`${query}: ${results.length} records, example ${match.url}`);
}
