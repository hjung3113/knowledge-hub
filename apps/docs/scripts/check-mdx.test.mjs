import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { checkContent } from './check-mdx.mjs';

const frontmatter = 'title: Page\nstatus: draft\n';
const page = (body = '', header = frontmatter) => `---\n${header}---\n${body}`;

function checkFiles(files) {
  const root = mkdtempSync(path.join(tmpdir(), 'kh-mdx-'));
  try {
    for (const [name, content] of Object.entries(files)) {
      const file = path.join(root, name);
      mkdirSync(path.dirname(file), { recursive: true });
      writeFileSync(file, content);
    }
    return checkContent(root);
  } finally {
    rmSync(root, { recursive: true });
  }
}

function assertIssue(files, pattern) {
  const issues = checkFiles(files);
  assert.ok(issues.some((issue) => pattern.test(issue)), JSON.stringify(issues));
}

test('validates title, status and provenance using the shared schema', () => {
  const metadata = 'source_repository: owner/repo\nverified_at: 2024-02-29\n';
  const revision = 'abcdef'.repeat(6) + 'abcd';
  const cases = [
    ['description: sample\nstatus: draft\n', /frontmatter title/],
    ['title: " "\nstatus: draft\n', /frontmatter title/],
    ['title: Page\n', /frontmatter status/],
    ['title: Page\nstatus: verified\n' + metadata, /frontmatter source_revision.*Required/],
    ['title: Page\nstatus: verified\n' + metadata + 'source_revision: bad\n', /frontmatter source_revision/],
    ["title: Page\nstatus: reviewed\nverified_at: '2026-02-29'\n", /frontmatter verified_at/],
    ['title: Page\nstatus: draft\n' + metadata, /frontmatter verified_at.*Forbidden/],
    ['title: Page\nstatus: sample\n' + metadata, /frontmatter verified_at.*Forbidden/],
    [frontmatter + 'full: sample\n', /frontmatter full/],
    [frontmatter + 'title: Duplicate\n', /invalid YAML frontmatter/],
  ];
  for (const [header, expected] of cases) {
    assertIssue({ 'index.mdx': page('', header) }, expected);
  }
  assert.deepEqual(checkFiles({
    'index.mdx': page(),
    'verified.mdx': page('', `title: Page\nstatus: 'verified' # provenance\n${metadata}source_revision: ${revision}\n`),
    'multiline.mdx': page('', 'title: >-\n  A multi-line\n  YAML title\nstatus: sample\nfull: true\n'),
  }), []);
});

test('accepts string attributes and actual code spans and blocks', () => {
  const body = [
    '<Card title="Fixture" href="/docs" />',
    '`<Unknown x={value} />`',
    '\n```mdx\nimport Kit from "fixture"\n{sample}\n```',
    '\n```mdx\nexport const frontmatter = { title: "Example" }\n```',
    '\n> ~~~mdx\n> <Unknown />\n> ~~~',
    '\n- sample\n  ```mdx\n  {sample}\n  ```',
  ].join('\n\n');
  assert.deepEqual(checkFiles({ 'index.mdx': page(body) }), []);
});

test('rejects disallowed JSX, attributes, expressions and ESM', () => {
  const cases = [
    ['<Unknown />', /not allowlisted/],
    ['<$Unknown />', /not allowlisted/],
    ['<비허용 />', /not allowlisted/],
    ['<iframe />', /not allowlisted/],
    ['<script />', /not allowlisted/],
    ['<Card title={value} />', /plain string literal/],
    ['<Card title />', /plain string literal/],
    ['<Card {...props} />', /plain string literal/],
    ['<Card title="`"><Unknown /></Card>`', /not allowlisted/],
    ['<Card onClick="fixture" />', /event handler/],
    ['Text {value}', /expressions are forbidden/],
    ['{value}', /expressions are forbidden/],
    ['<>text</>', /fragments/],
    ['import Kit from "fixture"', /import\/export/],
    ['export { value } from "fixture"', /import\/export/],
    ['export const frontmatter = { title: "Fixture" }', /import\/export/],
    ['`sample\n<Card />\n{value}\n`', /expressions are forbidden/],
    ['sample `text\n{value}\n`', /expressions are forbidden/],
    ['`sample\n# Heading {value}\n`', /expressions are forbidden/],
  ];
  for (const [body, expected] of cases) {
    assertIssue({ 'index.mdx': page(body) }, expected);
  }
});

test('rejects forbidden URL schemes in JSX, links, images and definitions', () => {
  for (const body of [
    '<a href="java&#x09;script:fixture">Link</a>',
    '<Card title="  JaVaScRiPt:fixture" />',
    '<Card href="vbscript:fixture" />',
    '<img src="data:text/html,fixture" />',
    '[link](java&#9;script:fixture)',
    '![image](vbscript:fixture)',
    '[definition]: data:text/html,fixture',
  ]) assertIssue({ 'index.mdx': page(body) }, /forbidden URL scheme/);
});

test('recognizes only CommonMark line endings at fence boundaries', () => {
  for (const separator of ['\u2028', '\u2029', '\u0085', '\v', '\f']) {
    assertIssue({ 'index.mdx': page("Text" + separator + "```\n<Unknown />\n") }, /not allowlisted/);
    assert.deepEqual(checkFiles({
      'index.mdx': page("```text\n" + separator + "<Unknown />\n```\n"),
    }), []);
  }
});

test('checks JSX after a fence ends with its block quote or list item', () => {
  for (const body of ['> ```mdx\n> <Unknown />\n\n<Other />', '- ```mdx\n  <Unknown />\n\n<Other />']) {
    const issues = checkFiles({ 'index.mdx': page(body) });
    assert.equal(issues.length, 1);
    assert.match(issues[0], /Other is not allowlisted/);
  }
});

test('resolves docs routes, relative pages and links from Markdown and JSX', () => {
  const files = {
    'index.mdx': page('[home](/docs/)\n[guide](/docs/guide?mode=1#top)\n[page](/docs/topic/)'),
    'guide/index.mdx': page([
      '<Card href="../topic.mdx#anchor" />',
      '[relative directory](../guide/)',
      '[absolute app path](/docs-other/path)',
      '[remote](https://example.invalid/guide)',
      '[fragment](#anchor)',
    ].join('\n\n')),
    'topic.mdx': page(),
    'meta.json': '{}',
  };
  assert.deepEqual(checkFiles(files), []);
  for (const body of [
    '[bad](/docs/missing)',
    '| Link |\n| --- |\n| [bad](/docs/missing) |',
    '<Card href="/docs/missing" />',
    '<img src="missing.mdx" />',
    '[reference]: /docs/missing',
    '![image](missing.mdx)',
    '[escape](../outside.mdx)',
    '[escape](/docs/%2e%2e/outside)',
    '[wrong extension](/docs/topic.mdx)',
  ]) assertIssue({ ...files, 'index.mdx': page(body) }, /missing local link target/);
});

test('fails closed on other content files and validates navigation JSON', () => {
  const issues = checkFiles({
    'index.mdx': page(),
    'nested/stray.md': 'Plain markdown',
    'meta.ts': 'export default {}',
    'nested/meta.json': '{',
    'arbitrary.json': '{}',
  });
  assert.equal(issues.length, 4);
  for (const name of ['nested/stray.md', 'meta.ts', 'nested/meta.json', 'arbitrary.json']) {
    assert.ok(issues.some((issue) => issue.startsWith(`${name}:`)), JSON.stringify(issues));
  }
});

test('rejects a symlinked content root or ancestor', () => {
  const base = mkdtempSync(path.join(tmpdir(), 'kh-mdx-link-'));
  try {
    mkdirSync(path.join(base, 'real/docs'), { recursive: true });
    writeFileSync(path.join(base, 'real/docs/index.mdx'), page());
    assert.deepEqual(checkContent(path.join(base, 'real/docs'), base), []);
    symlinkSync(path.join(base, 'real/docs'), path.join(base, 'linked-root'), 'dir');
    assert.match(checkContent(path.join(base, 'linked-root'), base).join('\n'), /must be a real directory/);
    symlinkSync(path.join(base, 'real'), path.join(base, 'linked-parent'), 'dir');
    assert.match(checkContent(path.join(base, 'linked-parent/docs'), base).join('\n'), /linked-parent/);
  } finally {
    rmSync(base, { recursive: true });
  }
});

test('skips hidden entries like the collection globs, so they are not link targets', () => {
  assertIssue({
    'index.mdx': page('<Card href="/docs/.hidden" title="x" />'),
    '.hidden.mdx': page(),
  }, /index\.mdx.*\/docs\/\.hidden/);
  assert.deepEqual(checkFiles({ 'index.mdx': page(), '.drafts/page.mdx': 'not checked', '.DS_Store': '' }), []);
});
