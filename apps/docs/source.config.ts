import { remarkMdxMermaid } from 'fumadocs-core/mdx-plugins';
import { defineConfig, defineDocs } from 'fumadocs-mdx/config';
import { frontmatterSchema } from './lib/frontmatter-schema.mjs';

export const docs = defineDocs({
  dir: 'content/docs',
  docs: { files: ['**/*.mdx'], schema: frontmatterSchema },
  meta: { files: ['**/meta.json'] },
});

export default defineConfig({
  mdxOptions: {
    remarkPlugins: [remarkMdxMermaid],
    // Index the text inside MDX components without serializing their JSX attributes.
    remarkStructureOptions: { filterElement: () => false },
  },
});
