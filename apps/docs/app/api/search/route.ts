import { createFromSource, type AdvancedIndex } from 'fumadocs-core/search/server';
import { fromMarkdown } from 'mdast-util-from-markdown';
import { gfmTableFromMarkdown } from 'mdast-util-gfm-table';
import { gfmTable } from 'micromark-extension-gfm-table';
import { source } from '@/lib/source';
import { createSearchTokenizer } from '@/lib/static-search';

function literalMarkdown(text: string) {
  // Encode ASCII punctuation and whitespace so metadata cannot start Markdown syntax.
  return text.replace(/[\t\n\r\x20-\x2f\x3a-\x40\x5b-\x60\x7b-\x7e]/g,
    (character) => `&#${character.charCodeAt(0)};`);
}

type MarkdownNode = ReturnType<typeof fromMarkdown>['children'][number];
type StructuredData = AdvancedIndex['structuredData'];
const characterReference = /&(?:#\d+|#x[\da-f]+|[a-z][\da-z]*);/i;

function decodeSearchText(markdown: string) {
  if (!characterReference.test(markdown)) return markdown;

  // Only the index sees decoded prose. The dialog still parses the original Markdown,
  // including references inside code spans that CommonMark treats as literal text.
  let decoded = '';
  let cursor = 0;
  function visit(node: MarkdownNode) {
    if ('children' in node) {
      node.children.forEach(visit);
    } else if (node.type === 'text') {
      const start = node.position?.start.offset;
      const end = node.position?.end.offset;
      if (start === undefined || end === undefined || !characterReference.test(markdown.slice(start, end))) return;
      decoded += markdown.slice(cursor, start) + node.value;
      cursor = end;
    }
  }
  // Table rows arrive as GFM tables; parse cells the way the dialog does so code spans never cross a pipe.
  fromMarkdown(markdown, { extensions: [gfmTable()], mdastExtensions: [gfmTableFromMarkdown()] })
    .children.forEach(visit);
  return decoded + markdown.slice(cursor);
}

const tokenizer = createSearchTokenizer();
export const revalidate = false;
export const { staticGET: GET } = createFromSource(source, {
  sort: { enabled: false },
  tokenizer: {
    ...tokenizer,
    tokenize(input, language, property) {
      return tokenizer.tokenize(property === 'content' ? decodeSearchText(input) : input, language, property);
    },
  },
  async buildIndex({ data, url }) {
    const { title, description } = data;
    // Fumadocs MDX can also provide a loader for lazily loaded pages.
    const structuredData = data.structuredData as StructuredData | (() => Promise<StructuredData>);
    return {
      id: url,
      url,
      title: literalMarkdown(title),
      description: description === undefined ? undefined : literalMarkdown(description),
      structuredData: typeof structuredData === 'function' ? await structuredData() : structuredData,
    };
  },
});
