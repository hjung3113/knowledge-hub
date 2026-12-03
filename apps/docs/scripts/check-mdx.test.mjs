import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { checkContent } from './check-mdx.mjs';
import { getComponentProps, getStorybookEntries } from '../lib/component-snapshots.ts';

const frontmatter = 'title: Page\nstatus: draft\n';
const page = (body = '', header = frontmatter) => `---\n${header}---\n${body}`;

function checkFiles(files, storybookSnapshot) {
  const root = mkdtempSync(path.join(tmpdir(), 'kh-mdx-'));
  try {
    for (const [name, content] of Object.entries(files)) {
      const file = path.join(root, name);
      mkdirSync(path.dirname(file), { recursive: true });
      writeFileSync(file, content);
    }
    return checkContent(root, undefined, storybookSnapshot);
  } finally {
    rmSync(root, { recursive: true });
  }
}

test('checks verified Storybook refs against the observed revision', () => {
  const batch = 'a'.repeat(40);
  const observed = 'b'.repeat(40);
  const snapshot = { revision: batch, observed_revision: observed };
  const ref = (rev, batchRev = '') =>
    `<SourceRef kind="storybook" storyId="test--default" rev="${rev}" status="verified" ${batchRev} />`;
  const pinned = `batchRev="${batch}"`;
  assert.deepEqual(checkFiles({ 'index.mdx': page(ref(observed, pinned)) }, snapshot), []);
  assert.match(checkFiles({ 'index.mdx': page(ref(batch)) }, snapshot).join('\n'), /observed revision/);
});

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
    ['title: Page\nstatus: reviewed\nsource_repository: malformed\n', /frontmatter source_repository/],
    ['title: Page\nstatus: reviewed\nsource_revision: ' + revision + '\n', /frontmatter source_repository.*Required/],
    ["title: Page\nstatus: reviewed\nverified_at: '2026-02-29'\n", /frontmatter verified_at/],
    ['title: Page\nstatus: draft\n' + metadata, /frontmatter verified_at.*Forbidden/],
    ['title: Page\nstatus: sample\n' + metadata, /frontmatter verified_at.*Forbidden/],
    [frontmatter + 'full: sample\n', /frontmatter full/],
    [frontmatter + 'feature_bundle: ../task\n', /frontmatter feature_bundle/],
    [frontmatter + 'feature_bundle: task\n', /frontmatter source_revision.*Required/],
    [frontmatter + 'title: Duplicate\n', /invalid YAML frontmatter/],
  ];
  for (const [header, expected] of cases) {
    assertIssue({ 'index.mdx': page('', header) }, expected);
  }
  assert.deepEqual(checkFiles({
    'index.mdx': page(),
    'flow.mdx': page('', frontmatter + `feature_bundle: task\nsource_repository: owner/repo\nsource_revision: ${revision}\n`),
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

test('accepts closed disclosures with Markdown and rejects disclosure attributes', () => {
  const body = '<details>\n<summary>근거 상세</summary>\n\n- 근거 <EvidenceStatus status="unknown" />\n\n</details>';
  assert.deepEqual(checkFiles({ 'index.mdx': page(body) }), []);
  assertIssue({ 'index.mdx': page(body.replace('<details>', '<details open="true">')) }, /details.*attributes/);
  assertIssue({ 'index.mdx': page(body.replace('<summary>', '<summary style="color:red">')) }, /summary.*attributes/);
});

test('rejects hidden wrappers on bundled pages', () => {
  const rev = '5f443aeff4ab5bba800ba19374b51366f81b370d';
  const header = frontmatter + `feature_bundle: finding\nsource_repository: hjung3113/analytics-platform\nsource_revision: ${rev}\n`;
  const claim = '- Unsupported policy <EvidenceStatus status="verified" />';
  const ref = `<SourceRef kind="git" repo="hjung3113/analytics-platform" rev="${rev}" path="platform/findings/src/index.ts" lines="L24" />`;
  for (const attribute of ['hidden="hidden"', 'hidden="false"', 'Hidden=""', 'hidden']) {
    assertIssue({ 'index.mdx': page(`${claim}\n\n  <Cards ${attribute}>${ref}</Cards>`, header) },
      /hidden attribute is forbidden on bundled pages/);
  }
  assert.deepEqual(checkFiles({ 'index.mdx': page(`${claim} ${ref}`, header) }), []);
  assert.deepEqual(checkFiles({ 'index.mdx': page('<Cards hidden="hidden">Example</Cards>') }), []);
});

test('accepts atlas components with valid literal attributes', () => {
  const rev = '5f443aeff4ab5bba800ba19374b51366f81b370d';
  const git = `kind="git" repo="owner/name" rev="${rev}" path="docs/path with spaces.md"`;
  const body = [
    '<EvidenceStatus status="blocked" />',
    '<TraceLayer layer="untraced" />',
    `<SourceRef ${git} lines="L24-L41" status="verified" />`,
    `<SourceRef ${git} lines="L24" />`,
    `<SourceRef ${git} />`,
    `<SourceRef kind="storybook" storyId="기초-색--docs" rev="${rev}" />`,
    `<SourceRef kind="storybook" storyId="폼-button--default" rev="${rev}" />`,
    '<SourceRef kind="document" url="https://github.com/owner/name/issues/2" label="Issue" />',
    '<SourceRef kind="document" url="https://github.com/owner/name/milestones" />',
    '<PropsTable component="DetailDrawer" />',
    '<LikeC4 model="platform" viewId="finding_frontend" label="Finding 화면" frame="dense" interaction="focus" />',
    '<LikeC4 viewId="services" label="샘플" interaction="browser" />',
    '<LikeC4 viewId="index" label="개요" />',
    '<StoryList title="떠 있는 표면/DetailDrawer" />',
  ].join('\n\n');
  assert.deepEqual(checkFiles({ 'index.mdx': page(body) }), []);
});

test('rejects inline Revision and children that atlas leaf components discard', () => {
  const ref = '<SourceRef kind="document" url="https://github.com/owner/name/issues/2">';
  for (const [body, pattern] of [
    ['<Revision status="verified" source_repository="other/analytics-platform" ' +
      'source_revision="5f443aeff4ab5bba800ba19374b51366f81b370d" verified_at="2026-11-25" />',
    /Revision is not allowlisted/],
    [`- Claim <EvidenceStatus status="verified">${ref.slice(0, -1)} /></EvidenceStatus>`,
      /EvidenceStatus cannot have children/],
    [`${ref}Invisible content</SourceRef>`, /SourceRef cannot have children/],
  ]) {
    assertIssue({ 'index.mdx': page(body) }, pattern);
  }
});

test('rejects author-supplied prop, variant and requiredness claims on PropsTable', () => {
  for (const attribute of ['prop="fabricated"', 'variant="missing: false"', 'requiredness="optional"']) {
    assertIssue({ 'index.mdx': page(`<PropsTable component="DetailDrawer" ${attribute} />`) }, /PropsTable.*Unrecognized key/);
  }
});

test('rejects missing, malformed and nonliteral atlas attributes', () => {
  const rev = '5f443aeff4ab5bba800ba19374b51366f81b370d';
  const git = `kind="git" repo="owner/name" rev="${rev}" path="docs/page.md"`;
  const cases = [
    [`<SourceRef ${git.replace(rev, '1234567')} />`, /SourceRef rev.*40-hex/],
    [`<SourceRef ${git.replace(rev, 'z'.repeat(40))} />`, /SourceRef rev.*40-hex/],
    [`<SourceRef ${git.replace('owner/name', 'owner/name/other')} />`, /SourceRef repo.*owner\/name/],
    [`<SourceRef ${git.replace('docs/page.md', '../page.md')} />`, /SourceRef path/],
    [`<SourceRef ${git} lines="24-41" />`, /SourceRef lines/],
    [`<SourceRef ${git} lines="L0" />`, /SourceRef lines/],
    [`<SourceRef ${git} lines="L41-L24" />`, /SourceRef lines/],
    [`<SourceRef ${git} lines="L9007199254740993-L9007199254740992" />`, /SourceRef lines/],
    ['<SourceRef kind="affine" />', /SourceRef kind/],
    ['<SourceRef />', /SourceRef kind/],
    [`<SourceRef ${git} status="draft" />`, /SourceRef status/],
    [`<SourceRef kind="git" repo="owner/name" rev="${rev}" />`, /SourceRef path/],
    [`<SourceRef kind="storybook" rev="${rev}" />`, /SourceRef storyId/],
    ['<SourceRef kind="storybook" storyId="book--docs" />', /SourceRef rev/],
    ['<SourceRef kind="storybook" storyId="book--docs" rev="abcdef0" />', /SourceRef rev/],
    ['<SourceRef kind="document" />', /SourceRef url/],
    ['<SourceRef kind="document" url="http://github.com/owner/name" />', /SourceRef url/],
    ['<SourceRef kind="document" url="https://github.com.example/owner/name" />', /SourceRef url/],
    ['<SourceRef kind="document" url="https://github.com@other.example/owner/name" />', /SourceRef url/],
    ['<SourceRef kind="document" url="https://github.com/owner/name" rev="short" />', /SourceRef attributes.*rev/],
    ['<SourceRef kind="document" url={"https://github.com/owner/name"} />', /plain string literal/],
    ['<EvidenceStatus status={"verified"} />', /plain string literal/],
    ['<EvidenceStatus status="sample" />', /EvidenceStatus status/],
    ['<LikeC4 viewId="services" label="샘플" frame="arbitrary" />', /LikeC4 frame/],
    ['<LikeC4 viewId="services" label="샘플" interaction="arbitrary" />', /LikeC4 interaction/],
    ['<EvidenceStatus status="verified" status="unknown" />', /duplicate status|MDX parse error/],
    ['<EvidenceStatus />', /EvidenceStatus status/],
    ['<TraceLayer layer="worker" />', /TraceLayer layer/],
    ['<TraceLayer />', /TraceLayer layer/],
    ['<PropsTable />', /PropsTable component/],
    ['<PropsTable component=" " />', /PropsTable component/],
    ['<PropsTable component="Callout" extra="x" />', /PropsTable attributes.*extra/],
    ['<PropsTable component={"Callout"} />', /plain string literal/],
    ['<StoryList />', /StoryList title/],
    ['<StoryList title="" />', /StoryList title/],
    ['<StoryList title="표시/Callout" extra="x" />', /StoryList attributes.*extra/],
    ['<StoryList title={"표시/Callout"} />', /plain string literal/],
  ];
  for (const [body, expected] of cases) {
    assertIssue({ 'index.mdx': page(body) }, expected);
  }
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
      '## Top',
      '## Anchor',
      '<Card href="../topic.mdx#anchor" />',
      '[relative directory](../guide/)',
      '[absolute app path](/docs-other/path)',
      '[remote](https://example.invalid/guide)',
      '[fragment](#anchor)',
    ].join('\n\n')),
    'topic.mdx': page('## Anchor'),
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

test('snapshot lookup data holds the five documented components and rejects unknown targets', () => {
  for (const [name, title] of [
    ['DetailDrawer', '떠 있는 표면/DetailDrawer'],
    ['ObjectRow', '표 데이터/ObjectRow'],
    ['DetailPanelSectionNav', '셸·패널/DetailPanelSectionNav'],
    ['Callout', '표시/Callout'],
    ['PermissionBlockedPanel', '표시/PermissionBlockedPanel'],
  ]) {
    const compResult = getComponentProps(name);
    assert.ok(compResult.props.length > 0, `expected props for ${name}`);
    const storyResult = getStorybookEntries(title);
    assert.ok(storyResult.docs.length > 0 && storyResult.stories.length > 0, `expected stories for ${title}`);
  }
  assert.throws(() => getComponentProps('NonexistentComponent'), /not in component-props\.json/);
  assert.throws(() => getStorybookEntries('없는/Title'), /not in storybook-index\.json/);
});

test('rejects a broken Finding table fragment', () => {
  const finding = 'server-data/database/finding.mdx';
  const issues = checkFiles({
    [finding]: page('## 문제 기록 [#findings]'),
    'features/finding/erd.mdx': page('[문제 기록](/docs/server-data/database/finding/#findigns)'),
  });
  assert.match(issues.join('\n'), /missing local heading fragment: .*#findigns/);
});

test('portal fragment checks preserve mixed-case explicit IDs and punctuation', () => {
  const issues = checkFiles({
    'index.mdx': page('## Mixed [#MixedCase]\n\n## Punctuation [#foo.bar]\n\n'
      + '[valid](#MixedCase) [valid](#foo.bar) [invalid](#mixedcase)'),
  });
  assert.equal(issues.length, 1);
  assert.match(issues[0], /missing local heading fragment: #mixedcase/);
});

test('accepts handbook figures, tiers and marks with valid attributes', () => {
  const body = [
    '<Shot src="/learn/part1/home.jpg" alt="홈 화면" label="그림 2-1" width="1440" height="900" ' +
      'marks="box hl 306 446 1104 142; pin 1 1380 455">',
    '플랫폼 홈 <Mark kind="plat" /> 플랫폼이 그림',
    '</Shot>',
    '<Tier title="플랫폼" tone="plat" note="메뉴는 본문만 만든다">',
    '<TierGroup title="화면 틀">',
    '- 공통 바깥 틀 <Mark kind="new" />',
    '</TierGroup>',
    '</Tier>',
  ].join('\n\n');
  assert.deepEqual(checkFiles({ 'index.mdx': page(body) }), []);
});

test('rejects handbook figures whose image, marks or tones are wrong', () => {
  const shot = (attributes) => `<Shot alt="화면" label="그림 1" width="1440" height="900" ${attributes}>캡션</Shot>`;
  const cases = [
    [shot('src="https://example.com/a.jpg"'), /Shot src/],
    [shot('src="/learn/../secret.jpg"'), /Shot src/],
    [shot('src="/learn/a.svg"'), /Shot src/],
    [shot('src="/learn/a.jpg" marks="box hl 10 10 0 5"'), /Shot marks.*size/],
    [shot('src="/learn/a.jpg" marks="box red 10 10 5 5"'), /Shot marks.*box <tone>/],
    [shot('src="/learn/a.jpg" marks="pin 0 10 10"'), /Shot marks.*pin <1-99>/],
    [shot('src="/learn/a.jpg" marks="pin 1 -4 10"'), /Shot marks.*whole pixel/],
    [shot('src="/learn/a.jpg" marks="circle 1 10 10"'), /Shot marks.*unknown mark/],
    [shot('src="/learn/a.jpg" marks="box hl 1400 10 41 5"'), /Shot marks.*outside the 1440x900/],
    [shot('src="/learn/a.jpg" marks="pin 2 10 901"'), /Shot marks.*outside the 1440x900/],
    ['<Shot src="/learn/a.jpg" alt="화면" width="1440" height="900">캡션</Shot>', /Shot label/],
    ['<Tier title="플랫폼" tone="grey">x</Tier>', /Tier tone/],
    ['<TierGroup>x</TierGroup>', /TierGroup title/],
    ['<Mark kind="star" />', /Mark kind/],
    ['<Mark kind="new">x</Mark>', /Mark cannot have children/],
  ];
  for (const [body, expected] of cases) {
    assertIssue({ 'index.mdx': page(body) }, expected);
  }
});

test('rejects reserved _openapi frontmatter before MDX compilation', () => {
  assertIssue({ 'index.mdx': page('', frontmatter + '_openapi:\n  structuredData:\n    headings: []\n') },
    /frontmatter _openapi/);
});
