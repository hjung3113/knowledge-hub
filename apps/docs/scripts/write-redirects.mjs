import { mkdir, readFile, stat, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const designSystem = '/docs/platform-foundation/design-system/';
const starting = '/docs/getting-started/';
const finding = '/docs/features/finding/';

export const redirects = {
  '/docs/': starting,
  '/docs/system-atlas/': starting + '#시스템-아틀라스',
  '/docs/system-atlas/architecture/': starting + '#시스템-구조',
  '/docs/system-atlas/platform/': starting + 'map/',
  '/docs/data-apis/': '/docs/server-data/',
  '/docs/data-apis/finding-erd/': finding + 'erd/',
  '/docs/flows/': '/docs/features/#흐름과-uml',
  '/docs/flows/finding-status-change/': finding + 'flow/',
  '/docs/features/finding/': finding + 'trace/',
  '/docs/design-system/': designSystem,
  '/docs/design-system/component-docs/': designSystem + 'component-docs/',
  '/docs/design-system/components/': designSystem + 'components/',
  '/docs/design-system/components/callout/': designSystem + 'components/callout/',
  '/docs/design-system/components/detail-drawer/': designSystem + 'components/detail-drawer/',
  '/docs/design-system/components/detail-panel-section-nav/': designSystem + 'components/detail-panel-section-nav/',
  '/docs/design-system/components/object-row/': designSystem + 'components/object-row/',
  '/docs/design-system/components/permission-blocked-panel/': designSystem + 'components/permission-blocked-panel/',
  '/docs/design-system/tokens/': designSystem + 'tokens/',
  '/docs/design-system/visual-guidelines/': designSystem + 'visual-guidelines/',
  '/docs/developer-guide/': '/docs/guides/',
  '/docs/developer-guide/getting-started/': '/docs/guides/getting-started/',
  '/docs/projects/': '/docs/decisions-operations/projects/',
};

function indexFile(root, route) {
  return path.join(root, route, 'index.html');
}

function redirectHtml(oldRoute, target) {
  const url = encodeURI(target);
  const splitAnchors = oldRoute === '/docs/system-atlas/platform/' ? Object.fromEntries(
    ['finding-컴포넌트', '화면에서-api까지', 'api에서-데이터베이스까지']
      .map((anchor) => [encodeURI('#' + anchor), finding + 'components/' + encodeURI('#' + anchor)]),
  ) : {};
  // Meta refresh covers the path. Preserve old bookmarks and route the split section separately.
  const preserveBookmark = `<script>
    if (location.hash) {
      const bookmarks = ${JSON.stringify(splitAnchors)};
      const destination = new URL(bookmarks[location.hash] ?? ${JSON.stringify(url)}, location.href);
      if (!bookmarks[location.hash]) destination.hash = location.hash;
      location.replace(destination.href);
    }
  </script>`;

  return `<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <title>문서 이동</title>
  ${preserveBookmark}
  <meta http-equiv="refresh" content="0; url=${url}">
  <link rel="canonical" href="${url}">
</head>
<body>
  <p><a href="${url}">이동한 문서 열기</a></p>
</body>
</html>
`;
}

export async function writeRedirects(root) {
  for (const [oldRoute, target] of Object.entries(redirects)) {
    const [targetRoute, anchor] = target.split('#');
    const targetFile = indexFile(root, targetRoute);
    if (Object.hasOwn(redirects, targetRoute) || !(await stat(targetFile)).isFile()) {
      throw new Error(`Redirect target must be an exported page: ${target}`);
    }
    if (anchor && !(await readFile(targetFile, 'utf8')).includes(`id="${anchor}"`)) {
      throw new Error(`Redirect target lacks anchor: ${target}`);
    }
    const file = indexFile(root, oldRoute);
    const html = redirectHtml(oldRoute, target);
    await mkdir(path.dirname(file), { recursive: true });
    // A previous copy of this redirect is safe to reuse, but never overwrite a real page.
    try {
      await writeFile(file, html, { flag: 'wx' });
    } catch (error) {
      if (error.code !== 'EEXIST' || await readFile(file, 'utf8') !== html) {
        throw error;
      }
    }
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  await writeRedirects(fileURLToPath(new URL('../out/', import.meta.url)));
}
