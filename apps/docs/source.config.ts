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
  },
});
