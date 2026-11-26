import { lstatSync, readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createProcessor } from '@mdx-js/mdx';
import { Parser } from 'acorn';
import acornJsx from 'acorn-jsx';
import { frontmatter } from 'fumadocs-core/content/md/frontmatter';
import { remarkMdxMermaid } from 'fumadocs-core/mdx-plugins';
import { applyMdxPreset } from 'fumadocs-mdx/config';
import { fromMarkdown } from 'mdast-util-from-markdown';
import { mdxFromMarkdown } from 'mdast-util-mdx';
import { mdxjsEsm } from 'micromark-extension-mdxjs-esm';
import { frontmatterSchema } from '../lib/frontmatter-schema.mjs';
import { atlasAttributes, mdxLeafTags } from '../lib/atlas-schema.mjs';

// Match the parse step of Fumadocs' default MDX compiler. Do not run transforms.
const parser = createProcessor({ ...await applyMdxPreset()('bundler'), format: 'mdx' });
// Compile linked pages with Fumadocs' heading transform and read its generated IDs.
const headingCompiler = createProcessor(await applyMdxPreset({
  remarkPlugins: [remarkMdxMermaid],
  remarkHeadingOptions: { generateToc: true },
  remarkImageOptions: false,
  rehypeCodeOptions: false,
})('bundler'));

// The loader also parses code frontmatter before it reaches the MDX compiler.
const codeFrontmatterOptions = {
  extensions: [mdxjsEsm({
    acorn: Parser.extend(acornJsx()),
    acornOptions: { ecmaVersion: 'latest', sourceType: 'module' },
    addResult: true,
  })],
  mdastExtensions: [mdxFromMarkdown()],
};
const appDir = fileURLToPath(new URL('..', import.meta.url));
const defaultRoot = path.join(appDir, 'content/docs');
const allowlistFile = new URL('../mdx-allowlist.json', import.meta.url);
const storybookFile = new URL('../../../atlas/snapshots/analytics-platform/storybook-index.json', import.meta.url);

export function parseMdxBody(content, lineOffset) {
  return parser.parse('\n'.repeat(lineOffset) + content);
}

function parsePage(source) {
  const { data, content, matter } = frontmatter(source);
  const lineOffset = matter.split('\n').length - 1;
  // Fumadocs pads the stripped frontmatter to preserve source line numbers.
  return { data, content, lineOffset, parseBody: () => parseMdxBody(content, lineOffset) };
}

function evidenceTree(node) {
  const { type, name, url, title, identifier, depth, position, attributes, children } = node;
  return {
    type, name, url, title, identifier, depth, line: position?.start.line,
    column: position?.start.column, endLine: position?.end.line, endColumn: position?.end.column,
    leaf: mdxLeafTags.has(name) || undefined,
    value: type === 'text' || type === 'inlineCode' ? node.value : undefined,
    attributes: attributes?.map(({ type, name, value }) => ({
      type, name, value: typeof value === 'string' ? value : null,
    })),
    children: children?.map(evidenceTree),
  };
}

function readAllowlist() {
  const names = JSON.parse(readFileSync(allowlistFile, 'utf8'));
  if (!Array.isArray(names) || !names.every((name) => typeof name === 'string' && name.length > 0)
    || new Set(names).size !== names.length) {
    throw new Error('expected an array of distinct tag names');
  }
  return new Set(names);
}

// The first path from anchor (exclusive) to root (inclusive) that is a symlink, or root itself when outside anchor.
function symlinkedPath(root, anchor) {
  const relative = path.relative(anchor, root);
  if (relative === '..' || relative.startsWith(`..${path.sep}`) || path.isAbsolute(relative)) return root;
  let current = anchor;
  for (const part of relative.split(path.sep).filter(Boolean)) {
    current = path.join(current, part);
    try {
      if (lstatSync(current).isSymbolicLink()) return current;
    } catch {
      return null;
    }
  }
  return null;
}

function* contentFiles(root, issue) {
  for (const entry of readdirSync(root, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
    // Fumadocs' content globs (`**/*.mdx`, `**/meta.json`) skip dot entries, so they are never published or linkable.
    if (entry.name.startsWith('.')) continue;
    const file = path.join(root, entry.name);
    if (entry.isDirectory()) yield* contentFiles(file, issue);
    else if (entry.isFile()) yield file;
    else issue(file, 'unsupported content entry');
  }
}

function localTarget(url, page, root, files) {
  const hash = url.indexOf('#');
  let target;
  try {
    target = decodeURIComponent(url.slice(0, hash < 0 ? undefined : hash).split('?', 1)[0]);
  } catch {
    return {};
  }
  if (/^(?:[a-z][a-z\d+.-]*:|\/\/)/i.test(target)) return { external: true };
  const isDocsRoute = target === '/docs' || target.startsWith('/docs/');
  if (target.startsWith('/') && !isDocsRoute) return { external: true };
  let fragment;
  try {
    fragment = hash < 0 ? '' : decodeURIComponent(url.slice(hash + 1));
  } catch {
    return {};
  }
  if (!target) return { file: page, fragment };
  const base = isDocsRoute
    ? path.resolve(root, target.slice('/docs'.length).replace(/^\/+/, ''))
    : path.resolve(path.dirname(page), target);
  const relative = path.relative(root, base);
  if (relative === '..' || relative.startsWith(`..${path.sep}`) || path.isAbsolute(relative)) return {};

  const { dir, name } = path.parse(base);
  const candidates = isDocsRoute
    ? (base === root ? [] : [`${base}.mdx`])
    : [base, path.join(dir, `${name}.mdx`)];
  candidates.push(path.join(base, 'index.mdx'));
  return { file: candidates.find((candidate) => files.has(candidate)), fragment };
}

function headingIds(file) {
  const { content, lineOffset } = parsePage(readFileSync(file, 'utf8'));
  const input = '\n'.repeat(lineOffset) + content;
  const compiled = headingCompiler.processSync({ path: file, value: input });
  return new Set(compiled.data.toc.map(({ url }) => url.slice(1)));
}

function checkPage(source, allowlist, issue, checkTarget, storybook) {
  let parsed;
  try {
    parsed = parsePage(source);
  } catch {
    issue('invalid YAML frontmatter');
    return;
  }

  const { data, content, lineOffset, parseBody } = parsed;
  const validated = frontmatterSchema.safeParse(data);
  if (!validated.success) {
    for (const error of validated.error.issues) {
      issue(`frontmatter ${error.path.join('.') || '<root>'}: ${error.message}`);
    }
  }

  function checkUrl(value, node, local = true) {
    const normalized = value.trim().replace(/[\x00-\x20\x7f]/g, '').toLowerCase();
    if (/^(?:javascript:|vbscript:|data:text\/html)/.test(normalized)) {
      issue('forbidden URL scheme', node);
    } else if (local) {
      const problem = checkTarget(value.trim());
      if (problem) issue(`${problem}: ${value}`, node);
    }
  }

  let tree;
  try {
    tree = parseBody();
  } catch (error) {
    issue(`MDX parse error at ${error.line ?? '?'}:${error.column ?? '?'}: ${error.reason ?? error.message}`);
    return;
  }
  function visit(node) {
    switch (node.type) {
      case 'mdxjsEsm':
        issue('MDX import/export is forbidden', node);
        break;
      case 'mdxFlowExpression':
      case 'mdxTextExpression':
        issue('MDX expressions are forbidden', node);
        break;
      case 'html':
        issue('raw HTML is forbidden', node);
        break;
      case 'mdxJsxFlowElement':
      case 'mdxJsxTextElement': {
        if (node.name === null) issue('MDX fragments are forbidden', node);
        else if (!allowlist.has(node.name)) issue(`MDX tag ${node.name} is not allowlisted`, node);
        if (mdxLeafTags.has(node.name) && node.children.length) {
          issue(`${node.name} cannot have children`, node);
        }
        if ((node.name === 'details' || node.name === 'summary') && node.attributes.length) {
          issue(`MDX tag ${node.name} does not accept attributes`, node);
        }
        const schema = atlasAttributes.get(node.name);
        const attributes = new Map();
        for (const attribute of node.attributes) {
          const name = attribute.type === 'mdxJsxAttribute' ? attribute.name.toLowerCase() : null;
          if (data?.feature_bundle && allowlist.has(node.name) && name === 'hidden') {
            issue('MDX hidden attribute is forbidden on bundled pages', attribute);
          }
          if (attribute.type !== 'mdxJsxAttribute' || typeof attribute.value !== 'string') {
            issue('MDX requires plain string literal attributes', attribute);
            continue;
          }
          if (name.startsWith('on')) issue('MDX event handler attributes are forbidden', attribute);
          checkUrl(attribute.value, attribute, name === 'href' || name === 'src');
          if (schema) {
            if (attributes.has(attribute.name)) issue(`${node.name}: duplicate ${attribute.name} attribute`, attribute);
            attributes.set(attribute.name, attribute.value);
          }
        }
        if (schema) {
          const result = schema.safeParse(Object.fromEntries(attributes));
          if (!result.success) {
            for (const error of result.error.issues) {
              issue(`${node.name} ${error.path.join('.') || 'attributes'}: ${error.message}`, node);
            }
          } else if (node.name === 'SourceRef' && result.data.kind === 'storybook') {
            const { rev, batchRev } = result.data;
            if (batchRev?.toLowerCase() === rev.toLowerCase()) {
              issue('Storybook SourceRef batch revision must differ from its observed revision', node);
            }
            if (data?.source_revision && (batchRev ?? rev) !== data.source_revision) {
              issue('Storybook SourceRef batch revision differs from page source_revision', node);
            }
            if (storybook) {
              if (rev !== (storybook.observed_revision ?? storybook.revision)) {
                issue("Storybook SourceRef differs from the snapshot's observed revision", node);
              }
              if ((batchRev ?? rev) !== storybook.revision) {
                issue('Storybook SourceRef batch revision differs from the snapshot', node);
              }
            }
          }
        }
        break;
      }
      case 'link':
      case 'image':
      case 'definition':
        checkUrl(node.url, node);
        break;
    }
    for (const child of node.children ?? []) visit(child);
  }
  visit(tree);

  if (/^export const frontmatter\b/m.test(content) && !tree.children.some((node) => node.type === 'mdxjsEsm')) {
    try {
      const prepass = fromMarkdown(content, codeFrontmatterOptions);
      for (const node of prepass.children) {
        if (node.type === 'mdxjsEsm' && node.data?.estree?.body.some((statement) =>
          statement.type === 'ExportNamedDeclaration'
          && statement.declaration?.declarations?.[0]?.id.name === 'frontmatter'
        )) {
          issue(`MDX code frontmatter is forbidden at line ${lineOffset + node.position.start.line}`);
        }
      }
    } catch {
      issue('could not parse MDX code frontmatter');
    }
  }
}

export function checkContent(root = defaultRoot, anchor, storybook) {
  root = path.resolve(root);
  anchor = path.resolve(anchor ?? (root === defaultRoot ? appDir : path.dirname(root)));
  const issues = [];
  function issue(file, message, node) {
    const start = node?.position?.start;
    const location = start ? `:${start.line}:${start.column}` : '';
    const line = `${path.relative(root, file) || '.'}${location}: ${message}`;
    issues.push(line.replace(/[\r\n\u0085\u2028\u2029]/g, ' '));
  }

  let allowlist;
  try {
    allowlist = readAllowlist();
  } catch {
    issue(root, 'invalid MDX allowlist');
    return issues;
  }
  if (root === defaultRoot && storybook === undefined) {
    try {
      storybook = JSON.parse(readFileSync(storybookFile, 'utf8')).snapshot;
      if (!/^[a-f\d]{40}$/i.test(storybook.revision)
        || !/^[a-f\d]{40}$/i.test(storybook.observed_revision ?? storybook.revision)) {
        throw new Error('invalid Storybook revision');
      }
    } catch {
      issue(root, 'invalid Storybook snapshot');
      return issues;
    }
  }

  const link = symlinkedPath(root, anchor);
  if (link) {
    issue(root, `content root must be a real directory under ${anchor}: ${link}`);
    return issues;
  }

  let files;
  try {
    files = new Set(contentFiles(root, issue));
  } catch {
    issue(root, 'could not list content files');
    return issues;
  }
  const headings = new Map();
  function checkTarget(url, page) {
    const { external, file, fragment } = localTarget(url, page, root, files);
    if (external) return;
    if (!file) return 'missing local link target';
    if (!fragment || !file.endsWith('.mdx')) return;
    if (!headings.has(file)) {
      try {
        headings.set(file, headingIds(file));
      } catch {
        headings.set(file, null);
      }
    }
    const ids = headings.get(file);
    if (!ids) return 'could not compile local heading fragments';
    if (!ids.has(fragment)) return 'missing local heading fragment';
  }

  let pageCount = 0;
  for (const file of files) {
    const isPage = file.endsWith('.mdx');
    if (!isPage && path.basename(file) !== 'meta.json') {
      issue(file, 'unsupported content file');
      continue;
    }
    let source;
    try {
      source = readFileSync(file, 'utf8');
    } catch {
      issue(file, 'could not read content file');
      continue;
    }
    if (isPage) {
      pageCount++;
      const currentStorybook = path.relative(root, file).split(path.sep).slice(0, 2).join('/') === 'decisions-operations/sync-log'
        ? undefined : storybook;
      checkPage(source, allowlist, (message, node) => issue(file, message, node),
        (url) => checkTarget(url, file), currentStorybook);
    } else {
      try {
        JSON.parse(source);
      } catch {
        issue(file, 'invalid navigation JSON');
      }
    }
  }
  if (!pageCount) issue(root, 'no MDX pages found');
  return issues;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  if (process.argv[2] === '--extract-evidence') {
    process.stdin.setEncoding('utf8');
    let input = '';
    for await (const chunk of process.stdin) input += chunk;
    const sources = JSON.parse(input);
    const pages = sources.map((source) => {
      try {
        const { data, parseBody } = parsePage(source);
        return { data, tree: evidenceTree(parseBody()) };
      } catch (error) {
        return { error: error.reason ?? error.message };
      }
    });
    console.log(JSON.stringify(pages));
  } else {
    const issues = checkContent();
    for (const issue of issues) console.error(issue);
    if (issues.length) process.exitCode = 1;
    else console.log('MDX, frontmatter and content links passed.');
  }
}
