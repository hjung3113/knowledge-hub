import { createFromSource } from 'fumadocs-core/search/server';
import { source } from '@/lib/source';
import { createSearchTokenizer } from '@/lib/static-search';

export const revalidate = false;
export const { staticGET: GET } = createFromSource(source, {
  sort: { enabled: false },
  tokenizer: createSearchTokenizer(),
});
