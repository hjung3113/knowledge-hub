import { spawnSync } from 'node:child_process';
import { readFileSync, readdirSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { frontmatter } from 'fumadocs-core/content/md/frontmatter';
import { JSDOM } from 'jsdom';
import { erOverview } from '../lib/er-overview.mjs';
import { parseMdxBody } from './check-mdx.mjs';

const appDir = fileURLToPath(new URL('..', import.meta.url));
const modelRoot = path.resolve(appDir, '../../atlas/models');

export function* mermaidBlocks(node) {
  if (node.type === 'code' && node.lang === 'mermaid') yield node;
  for (const child of node.children ?? []) yield* mermaidBlocks(child);
}

export async function checkMermaid(root = path.join(appDir, 'content/docs')) {
  const dom = new JSDOM('');
  const names = ['window', 'document', 'navigator'];
  const previous = names.map((name) => Object.getOwnPropertyDescriptor(globalThis, name));
  for (const name of names) {
    Object.defineProperty(globalThis, name, { configurable: true, value: dom.window[name] });
  }

  try {
    const { default: mermaid } = await import('mermaid');
    const issues = [];
    for (const entry of readdirSync(root, { recursive: true, withFileTypes: true })) {
      if (!entry.isFile() || !entry.name.endsWith('.mdx')) continue;
      const file = path.join(entry.parentPath, entry.name);
      const relative = path.relative(root, file);
      if (relative.split(path.sep).some((part) => part.startsWith('.'))) continue;
      const { content, matter } = frontmatter(readFileSync(file, 'utf8'));
      const tree = parseMdxBody(content, matter.split('\n').length - 1);
      for (const block of mermaidBlocks(tree)) {
        try {
          await mermaid.parse(block.value);
          const overview = erOverview(block.value);
          if (overview) await mermaid.parse(overview);
        } catch (error) {
          issues.push(`${relative}:${block.position.start.line}:${block.position.start.column}: ${error.message}`);
        }
      }
    }
    return issues;
  } finally {
    dom.window.close();
    for (const [index, name] of names.entries()) {
      if (previous[index]) Object.defineProperty(globalThis, name, previous[index]);
      else delete globalThis[name];
    }
  }
}

export function checkLikeC4(root = modelRoot) {
  const issues = [];
  const cli = path.join(appDir, 'node_modules/.bin/likec4');
  for (const model of readdirSync(root, { withFileTypes: true }).filter((entry) => entry.isDirectory())) {
    const result = spawnSync(cli, ['validate', '--no-layout', '--json', '--max-warnings', '0', path.join(root, model.name)], {
      encoding: 'utf8',
    });
    if (result.status !== 0) {
      issues.push(`${path.join(root, model.name)}: ${result.error ?? result.stdout}${result.stderr ?? ''}`.trim());
    }
  }
  return issues;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const issues = [...checkLikeC4(), ...await checkMermaid()];
  for (const issue of issues) console.error(issue);
  if (issues.length) process.exitCode = 1;
  else console.log('LikeC4 and Mermaid syntax checks passed.');
}
