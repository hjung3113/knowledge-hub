import type { StaticOptions } from 'fumadocs-core/search/client/orama-static';
import { create, type Tokenizer } from 'zbsearch';

export function createSearchTokenizer(): Tokenizer {
  return {
    language: 'multilingual',
    normalizationCache: new Map(),
    tokenize(input, _language, property) {
      // Result URLs, breadcrumbs and record IDs are metadata for display and grouping.
      if (property && property !== 'content') return [];
      const tokens: string[] = [];
      for (const part of input.normalize('NFC').toLowerCase().split(/([가-힣]+)/u)) {
        if (/^[가-힣]{2}/u.test(part)) {
          // Overlapping syllable pairs match inside compounds and before particles.
          for (let i = 0; i < part.length - 1; i++) {
            tokens.push(part.slice(i, i + 2));
          }
        } else {
          tokens.push(...(part.match(/[\p{L}\p{M}\p{N}]+/gu) ?? []));
        }
      }
      return tokens;
    },
  };
}

export const staticSearchOptions = {
  from: '/api/search',
  initDB: () => create({
    // Fumadocs loads the exported schema and index into this database.
    schema: { _: 'string' },
    components: { tokenizer: createSearchTokenizer() },
  }),
  search: { threshold: 0 }, // Require all query tokens in the same search record.
} satisfies StaticOptions;
