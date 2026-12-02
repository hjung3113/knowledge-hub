import assert from 'node:assert/strict';
import test from 'node:test';
import { staticClient } from 'fumadocs-core/search/client/orama-static';
import { createSearchAPI } from 'fumadocs-core/search/server';
import { createSearchTokenizer, staticSearchOptions } from '../lib/static-search.ts';

const cases = [
  ['권한', '권한을 요청한다.'],
  ['권한', '메뉴접근권한은 미리 요청한다.'],
  ['메뉴접근권한', '메뉴접근권한을 확인한다.'],
  ['Scope', '요청에 SCOPE를 지정한다.'],
  ['설비', '대상 설비를 선택한다.'],
  ['조회 선언', '조회 선언을 등록한다.'],
  ['Finding', 'finding을 검토한다.'],
  ['상세 패널', '상세 패널을 연다.'],
];

const { staticGET } = createSearchAPI('advanced', {
  tokenizer: createSearchTokenizer(),
  indexes: cases.map(([, content], index) => {
    const url = `/docs/fixture-${index}/`;
    return {
      id: url,
      url,
      title: `문서 ${index}`,
      structuredData: { headings: [], contents: [{ content }] },
    };
  }),
});
const response = await staticGET();
const from = `data:application/json;base64,${Buffer.from(await response.text()).toString('base64')}`;
const client = staticClient({ ...staticSearchOptions, from });

for (const [query, content] of cases) {
  test(`${query} finds "${content}"`, async () => {
    const results = await client.search(query);
    assert.ok(results.some((result) => result.type === 'text' && result.content === content));
  });
}

test('an unrelated query returns no results', async () => {
  assert.deepEqual(await client.search('해왕성'), []);
});
