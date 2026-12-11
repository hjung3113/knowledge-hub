import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

// Interactive flow pages in public/atlas embed the sequence they draw as a
// flow-data JSON block. Each page must keep every Mermaid message of its source
// flow.mdx (sender, receiver, label, direction) and the same platform revision.
const docsDir = fileURLToPath(new URL('..', import.meta.url));
const repoDir = path.resolve(docsDir, '../..');
const atlasDir = path.join(docsDir, 'public/atlas');

export function flowData(html) {
  const match = html.match(/<script type="application\/json" id="flow-data">([\s\S]*?)<\/script>/);
  return match && JSON.parse(match[1]);
}

export function sourceMessages(mdx) {
  const aliases = new Map();
  const messages = [];
  for (const block of mdx.matchAll(/```mermaid\n([\s\S]*?)```/g)) {
    for (const raw of block[1].split('\n')) {
      const line = raw.trim();
      const participant = line.match(/^participant (\w+) as (.+)$/);
      if (participant) aliases.set(participant[1], participant[2].trim());
      const message = line.match(/^(\w+)\s*(-->>|->>)\s*(\w+)\s*:\s*(.*)$/);
      if (message) {
        const [, from, arrow, to, label] = message;
        messages.push([aliases.get(from), aliases.get(to), label.replace(/^\d+\.\s*/, ''), arrow === '-->>'].join(' | '));
      }
    }
  }
  return messages;
}

export function pageMessages(data) {
  const labels = new Map(data.participants.map((p) => [p.id, p.label]));
  const messages = [];
  const walk = (items) => {
    for (const item of items) {
      if (item.operands) item.operands.forEach(([, children]) => walk(children));
      else if (!item.note) messages.push([labels.get(item.from), labels.get(item.to), item.label, item.response].join(' | '));
    }
  };
  walk(data.sequence);
  return messages;
}

const pages = readdirSync(atlasDir)
  .filter((name) => name.endsWith('-flow.html'))
  .map((name) => ({ name, data: flowData(readFileSync(path.join(atlasDir, name), 'utf8')) }))
  .filter((page) => page.data);

test('atlas flow pages with flow-data exist', () => {
  assert.ok(pages.length > 0);
});

for (const { name, data } of pages) {
  test(`${name} draws every message of its source flow in order`, () => {
    const mdx = readFileSync(path.join(repoDir, data.source), 'utf8');
    assert.deepEqual(pageMessages(data), sourceMessages(mdx));
  });

  test(`${name} cites the source revision of its flow`, () => {
    const mdx = readFileSync(path.join(repoDir, data.source), 'utf8');
    assert.equal(data.revision, mdx.match(/^source_revision: (\w+)$/m)[1]);
    assert.ok(mdx.includes(`(/atlas/${name})`), `${data.source} links to /atlas/${name}`);
  });
}
