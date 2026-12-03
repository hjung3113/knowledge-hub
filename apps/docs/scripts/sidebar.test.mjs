import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { extname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { frontmatter } from 'fumadocs-core/content/md/frontmatter';
import { loader } from 'fumadocs-core/source';

const root = fileURLToPath(new URL('../content/docs/', import.meta.url));

test('sidebar folders use their landing pages as links without repeating their titles', () => {
  const files = readdirSync(root, { recursive: true, withFileTypes: true }).flatMap((entry) => {
    if (!entry.isFile()) return [];
    const pathname = join(entry.parentPath, entry.name);
    const path = pathname.slice(root.length);
    if (entry.name === 'meta.json') {
      return [{ type: 'meta', path, data: JSON.parse(readFileSync(pathname, 'utf8')) }];
    }
    if (extname(path) === '.mdx') {
      return [{ type: 'page', path, data: frontmatter(readFileSync(pathname, 'utf8')).data }];
    }
    return [];
  });
  const metaByPath = new Map(files.filter((file) => file.type === 'meta').map(({ path, data }) => [path, data]));
  const { pageTree } = loader({ baseUrl: '/docs', source: { files } });

  function visit(nodes) {
    for (const node of nodes) {
      if (node.type !== 'folder') continue;
      const { folder, meta } = node.$ref;
      const landing = metaByPath.get(meta)?.pagesIndex ?? 'index';
      const landingPath = join(folder, landing).replace(/\/index$/, '');
      assert.equal(node.index?.url, `/docs/${landingPath}`);
      for (const child of node.children) {
        assert.notEqual(child.name, node.name, `${folder} repeats "${node.name}"`);
        if (child.type === 'page') assert.notEqual(child.url, node.index.url);
      }
      visit(node.children);
    }
  }

  assert.equal(pageTree.children.length, 8);
  visit(pageTree.children);
});
